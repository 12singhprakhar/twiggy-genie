"""Validate both v1 representations before opening a write transaction."""

import argparse
import csv
import json
from collections import Counter
from datetime import time
from pathlib import Path
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy.engine import Connection

from app.config import Settings
from app.database import make_engine
from app.guardrails.allergens import CODES, label, normalize_allergen
from app.models import Allergen, Dish, Restaurant, dish_allergens

DATA = Path(__file__).resolve().parents[2] / "data"
Row = dict[str, Any]
Name = Annotated[str, Field(min_length=1, pattern=r"\S")]
RestaurantID = Annotated[str, Field(pattern=r"^R[0-9]{3}$")]


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    id: str
    name: Name
    rating: float = Field(ge=0, le=5, multiple_of=0.1)

    @field_validator("*", mode="before")
    @classmethod
    def reject_nul(cls, value: Any) -> Any:
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("NUL character")
        return value


class Venue(Source):
    id: RestaurantID
    city: Name
    cuisine: Name
    description: Name
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    open_hours: str = Field(
        pattern=r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$"
    )
    is_open: bool
    price_band: int = Field(ge=1, le=4)

    @field_validator("open_hours")
    @classmethod
    def check_hours(cls, value: str) -> str:
        if value[:5] == value[6:]:
            raise ValueError("ambiguous operating hours")
        return value


class MenuEntry(Source):
    id: str = Field(pattern=r"^D[0-9]{4}$")
    restaurant_id: RestaurantID
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    allergens: list[str]
    price: int = Field(gt=0, le=(2**63 - 1) // 100)
    prep_minutes: int = Field(gt=0, le=2**31 - 1)

    @field_validator("veg_type", mode="before")
    @classmethod
    def normalize_diet(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        key = label(value)
        return {
            "vegetarian": "veg",
            "non_veg": "nonveg",
            "non_vegetarian": "nonveg",
            "nonvegetarian": "nonveg",
        }.get(key, key)

    @field_validator("allergens")
    @classmethod
    def normalize_labels(cls, values: list[str]) -> list[str]:
        return sorted({normalize_allergen(v) for v in values})

    @model_validator(mode="after")
    def check_diet(self):
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError("Jain flag conflicts with diet")
        if self.veg_type == "egg" and "egg" not in self.allergens:
            raise ValueError("egg classification missing egg allergen")
        return self


class InvalidBatch(ValueError):
    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("\n".join(issues))


def unique_fields(pairs: list[tuple[str, Any]]) -> Row:
    """Reject repeated JSON keys before a later value can hide safety data."""
    row: Row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError(f"duplicate JSON field {key!r}")
        row[key] = value
    return row


def read_rows(
    directory: Path, stem: str, model: type[Source], issues: list[str]
) -> list[Row]:
    source = directory / f"{stem}.json"
    try:
        raw = json.loads(
            source.read_text(encoding="utf-8"), object_pairs_hook=unique_fields
        )
        if not isinstance(raw, list) or not raw:
            raise ValueError("expected nonempty array")
        with (directory / f"{stem}.csv").open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            mirror = list(reader)
            if sorted(reader.fieldnames or []) != sorted(model.model_fields) or len(
                raw
            ) != len(mirror):
                issues.append(f"{stem}.csv: header or row count mismatch")
    except (OSError, ValueError, csv.Error) as exc:
        issues.append(f"{stem}: {exc}")
        return []
    rows = []
    seen = set()
    for n, item in enumerate(raw, 1):
        location = f"{source.name} record {n}"
        try:
            parsed = model.model_validate(item)
        except ValidationError as exc:
            for error in exc.errors(include_input=False):
                issues.append(f"{location} {error['loc']}: {error['msg']}")
            continue
        if parsed.id in seen:
            issues.append(f"{location}: duplicate ID {parsed.id}")
        seen.add(parsed.id)
        expected = {
            k: ";".join(v) if isinstance(v, list) else str(v) for k, v in item.items()
        }
        if n > len(mirror) or expected != mirror[n - 1]:
            issues.append(f"{location} {parsed.id}: CSV mismatch")
        rows.append(parsed.model_dump())
    return rows


def load_catalogue(
    directory: Path = DATA,
) -> tuple[list[Row], list[Row], dict[str, list[str]], Counter]:
    issues: list[str] = []
    venues = read_rows(directory, "restaurants", Venue, issues)
    dishes = read_rows(directory, "dishes", MenuEntry, issues)
    ids = {r["id"] for r in venues}
    warnings = Counter()
    links = {}
    for row in venues:
        row["opens_at"], row["closes_at"] = map(
            time.fromisoformat, row.pop("open_hours").split("-")
        )
        if (
            row["description"]
            != f"{row['cuisine']} favourites in {row['city']}, cooked fresh."
        ):
            warnings["nonstandard_untrusted_description"] += 1
    for row in dishes:
        if row["restaurant_id"] not in ids:
            issues.append(
                f"dishes.json {row['id']}: missing restaurant {row['restaurant_id']}"
            )
        if row["spice_level"] == 0:
            warnings["zero_spice"] += 1
        if not row["allergens"]:
            warnings["empty_allergen_list"] += 1
        links[row["id"]] = row.pop("allergens")
        row["price_paise"] = row.pop("price") * 100
        row["allergen_state"] = "declared"
    if issues:
        raise InvalidBatch(issues)
    return venues, dishes, links, warnings


def merge(
    conn: Connection, table: sa.Table, rows: list[Row], extra_changes: set[str]
) -> Row:
    from sqlalchemy.dialects.postgresql import insert

    existing = set(conn.scalars(sa.select(table.c.id)))
    stmt = insert(table)
    fields = [key for key in rows[0] if key != "id"]
    upsert = stmt.on_conflict_do_update(
        index_elements=[table.c.id],
        set_={k: stmt.excluded[k] for k in fields},
        where=sa.or_(*(table.c[k].is_distinct_from(stmt.excluded[k]) for k in fields)),
    ).returning(table.c.id)
    # Bound the size of each PostgreSQL statement without splitting the transaction.
    changed = (
        set(
            conn.scalars(upsert.execution_options(insertmanyvalues_page_size=100), rows)
        )
        | extra_changes
    )
    return {
        "inserted": len(changed - existing),
        "updated": len(changed & existing),
        "unchanged": len(rows) - len(changed),
    }


def seed(conn: Connection, directory: Path = DATA) -> Row:
    """Caller owns the transaction. Serialize concurrent catalogue writers."""
    from sqlalchemy.dialects.postgresql import insert

    venues, dishes, links, warnings = load_catalogue(directory)
    conn.execute(
        sa.text(
            "LOCK TABLE restaurants, dishes, allergens, dish_allergens IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    owners = dict(conn.execute(sa.select(Dish.id, Dish.restaurant_id)).tuples().all())
    conflicts = [
        f"dishes.json {row['id']}: cannot reassign an existing dish to another restaurant"
        for row in dishes
        if row["id"] in owners and owners[row["id"]] != row["restaurant_id"]
    ]
    if conflicts:
        raise InvalidBatch(conflicts)
    restaurants = merge(conn, Restaurant.__table__, venues, set())
    conn.execute(
        insert(Allergen).on_conflict_do_nothing(), [{"code": c} for c in sorted(CODES)]
    )
    previous = {k: [] for k in links}
    for dish, code in conn.execute(
        sa.select(dish_allergens).order_by(dish_allergens.c.allergen_code)
    ):
        if dish in previous:
            previous[dish].append(code)
    changed = {k for k in links if previous[k] != links[k]}
    menu = merge(conn, Dish.__table__, dishes, changed)
    if changed:
        conn.execute(
            dish_allergens.delete().where(dish_allergens.c.dish_id.in_(sorted(changed)))
        )
        pairs = [
            {"dish_id": key, "allergen_code": code}
            for key in sorted(changed)
            for code in links[key]
        ]
        if pairs:
            conn.execute(dish_allergens.insert(), pairs)
    return {
        "restaurants": restaurants,
        "dishes": menu,
        "warnings": warnings,
        "rejected": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    args = parser.parse_args()
    engine = make_engine(Settings())
    try:
        with engine.begin() as conn:
            report = seed(conn, args.data_dir)
    except InvalidBatch as exc:
        print(
            json.dumps(
                {
                    "committed": False,
                    "errors": exc.issues,
                    "issue_count": len(exc.issues),
                }
            )
        )
        return 1
    finally:
        engine.dispose()
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
