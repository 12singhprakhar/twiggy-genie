from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.guardrails.allergens import normalize_allergen

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
Paise = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
Address = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00-\x1f]+$"
    ),
]
Label = Annotated[str, Field(max_length=64), AfterValidator(normalize_allergen)]
Allergens = Annotated[
    list[Label], Field(max_length=64), AfterValidator(lambda items: sorted(set(items)))
]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Pin(Body):
    lat: float = Field(strict=True, ge=-90, le=90)
    lng: float = Field(strict=True, ge=-180, le=180)


class ProfileInput(Body):
    city: City
    diet: Diet
    allergens: Allergens
    address: Address | None = None
    pin: Pin | None = None
    default_budget_paise: Paise | None = None


class ProfileView(ProfileInput):
    city_estimate: Pin | None = None


class ProfilePatch(Body):
    city: City | None = None
    diet: Diet | None = None
    allergens: Allergens | None = None
    address: Address | None = None
    pin: Pin | None = None
    default_budget_paise: Paise | None = None

    @model_validator(mode="after")
    def require_fields(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, k) is None
            for k in self.model_fields_set & {"city", "diet", "allergens"}
        ):
            raise ValueError("Supply profile changes and retain required fields")
        return self


class Credentials(Body):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def plain_email(cls, value: object) -> str:
        if (
            not isinstance(value, str)
            or len(value) > 254
            or any(c in value for c in "<>\r\n\x00")
        ):
            raise ValueError("Invalid email")
        return value.strip().lower()


class Signup(Credentials):
    profile: ProfileInput

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value().strip()) < 12:
            raise ValueError("Use at least 12 characters")
        return value


class Evaluation(Body):
    diet: Diet
    allergens: Allergens
    city: City
    budget: int | None = Field(default=None, strict=True, ge=0, le=(2**63 - 1) // 100)


class Token(BaseModel):
    token: str = Field(repr=False)


class Identity(BaseModel):
    id: UUID
    email: str | None
    kind: Literal["regular", "eval"]
