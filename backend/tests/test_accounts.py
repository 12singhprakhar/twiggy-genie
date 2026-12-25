from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.auth.dependencies import authenticate, get_session
from app.auth.security import issue_token
from app.config import Settings
from app.main import create_app
from app.models import Cart, Confirmation, User

PROFILE = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanuts"]}
EVAL = {**PROFILE, "budget": 500}
SIGNUP = {
    "profile": PROFILE,
    "email": "Alice@Example.com",
    "password": "correct horse battery staple",
}


@pytest.fixture
def client(db):
    connection = db.connection()

    def isolated():
        with Session(
            connection, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as session:
            yield session

    app = create_app(
        Settings(jwt_secret="isolated-test-key-" * 4, simulator_enabled=False)
    )
    app.dependency_overrides[get_session] = isolated
    with TestClient(app) as http:
        yield http


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def evaluation(client, body=None):
    response = client.post("/api/eval/token", json=EVAL if body is None else body)
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"token"}
    assert response.headers["cache-control"] == "no-store"
    return response.json()["token"]


def test_signup_login(client, db):
    signup = client.post("/api/auth/signup", json=SIGNUP)
    assert signup.status_code == 201 and set(signup.json()) == {"token"}
    me = client.get("/api/auth/me", headers=auth(signup.json()["token"])).json()
    assert me == {"id": me["id"], "email": "alice@example.com", "kind": "regular"}
    user = db.get(User, UUID(me["id"]))
    assert user.password_hash.startswith("$argon2id$")
    assert SIGNUP["password"] not in user.password_hash
    duplicate = client.post("/api/auth/signup", json={**SIGNUP, "email": me["email"]})
    assert duplicate.status_code == 409
    login = client.post(
        "/api/auth/login", json={"email": me["email"], "password": SIGNUP["password"]}
    )
    assert login.status_code == 200
    assert client.get("/api/auth/me", headers=auth(login.json()["token"])).json() == me
    assert user.password_hash not in signup.text + login.text + duplicate.text


def test_wrong_password_and_unknown_account(client):
    client.post("/api/auth/signup", json=SIGNUP)
    responses = [
        client.post("/api/auth/login", json={"email": email, "password": "wrong"})
        for email in (SIGNUP["email"], "absent@example.org")
    ]
    assert all(r.status_code == 401 for r in responses)
    assert responses[0].json() == responses[1].json()


@pytest.mark.parametrize(
    "fields",
    [
        {"password": "short"},
        {"password": " " * 15},
        {"email": "broken"},
        {"email": "A <a@example.com>"},
        {"password": "x" * 129},
    ],
)
def test_invalid_signup(client, fields):
    response = client.post("/api/auth/signup", json={**SIGNUP, **fields})
    assert response.status_code == 422 and SIGNUP["password"] not in response.text


@pytest.mark.parametrize("diet", ["veg", "nonveg", "eggetarian", "jain"])
def test_contract_and_common_verifier(client, db, diet):
    token = evaluation(client, {**EVAL, "diet": diet})
    user = authenticate(db, client.app.state.settings, token)
    assert user.kind == "eval" and user.email is None and user.expires_at is not None
    response = client.get("/api/profile", headers=auth(token))
    assert response.status_code == 200
    profile = response.json()
    assert profile["diet"] == diet and profile["allergens"] == ["peanut"]
    assert profile["default_budget_paise"] == 50000 and profile["address"] is None
    assert profile["pin"] is None
    assert profile["city_estimate"]["lat"] == pytest.approx(12.96801, abs=0.00001)


def test_isolation(client):
    first, second = evaluation(client), evaluation(client)
    identities = [
        client.get("/api/auth/me", headers=auth(t)).json() for t in (first, second)
    ]
    assert identities[0]["id"] != identities[1]["id"]
    for field in ("id", "user_id", "sub", "email", "kind", "password"):
        attack = {field: identities[0]["id"]}
        assert (
            client.post("/api/eval/token", json={**EVAL, **attack}).status_code == 422
        )
        assert (
            client.patch("/api/profile", json=attack, headers=auth(second)).status_code
            == 422
        )
    patch = {
        "address": "Office",
        "city": "Delhi",
        "allergens": ["milk", "Dairy", "TREE nuts", "groundnut"],
        "default_budget_paise": 0,
    }
    changed = client.patch("/api/profile", json=patch, headers=auth(first)).json()
    assert changed["allergens"] == ["dairy", "peanut", "tree_nut"]
    assert changed["default_budget_paise"] == 0
    assert changed["city_estimate"]["lat"] == pytest.approx(28.62248, abs=0.00001)
    untouched = client.get(
        "/api/profile", headers=auth(second), params={"user_id": identities[0]["id"]}
    ).json()
    assert untouched["city"] == PROFILE["city"] and untouched["address"] is None


def test_regular_and_eval_separation(client):
    regular = client.post("/api/auth/signup", json=SIGNUP).json()["token"]
    token = evaluation(client, PROFILE)
    assert (
        client.patch(
            "/api/profile", headers=auth(token), json={"address": "other"}
        ).status_code
        == 200
    )
    profile = client.get("/api/profile", headers=auth(regular)).json()
    assert profile["address"] is None and profile["city_estimate"] is None
    assert (
        client.get("/api/profile", headers=auth(token)).json()["default_budget_paise"]
        is None
    )


@pytest.mark.parametrize(
    "patch",
    [
        {},
        {"city": "Unknown"},
        {"diet": "egg"},
        {"allergens": None},
        {"allergens": ["nuts"]},
        {"default_budget_paise": False},
        {"default_budget_paise": -1},
        {"pin": {"lat": 91, "lng": 12}},
        {"address": "  "},
    ],
)
def test_profile_validation(client, patch):
    assert (
        client.patch(
            "/api/profile", headers=auth(evaluation(client)), json=patch
        ).status_code
        == 422
    )


def test_invalidation_and_clear(client, db):
    token = evaluation(client)
    user = authenticate(db, client.app.state.settings, token)
    cart = Cart(user_id=user.id)
    db.add(cart)
    db.flush()
    confirmation = Confirmation(
        cart_id=cart.id,
        user_id=user.id,
        cart_version=cart.version,
        total_paise=100,
        token_digest=uuid4().hex,
        constraint_snapshot={},
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    db.add(confirmation)
    db.flush()
    first = {"address": "Office", "pin": {"lat": 12.9, "lng": 77.5}}
    assert (
        client.patch("/api/profile", headers=auth(token), json=first).json()["pin"]
        == first["pin"]
    )
    db.refresh(confirmation)
    assert confirmation.invalidated_at is not None
    cleared = client.patch(
        "/api/profile",
        headers=auth(token),
        json={"address": None, "default_budget_paise": None},
    ).json()
    assert (
        cleared["address"] is cleared["pin"] is cleared["default_budget_paise"] is None
    )


def test_unauthorized(client):
    for method, path in [
        ("GET", "/api/auth/me"),
        ("GET", "/api/profile"),
        ("PATCH", "/api/profile"),
    ]:
        response = client.request(method, path, json=PROFILE)
        assert (
            response.status_code == 401
            and response.headers["www-authenticate"] == "Bearer"
        )


def test_invalid_tokens(client):
    settings = client.app.state.settings
    token = evaluation(client)
    key = settings.jwt_secret.get_secret_value()
    claims = jwt.decode(token, key, algorithms=["HS256"], audience="twiggy-commerce")
    expired = issue_token(
        settings, UUID(claims["sub"]), datetime.now(UTC) - timedelta(days=2)
    )
    for invalid in [
        "invalid",
        expired,
        jwt.encode(claims, "wrong-key" * 6, algorithm="HS256"),
        jwt.encode({**claims, "aud": "other"}, key, algorithm="HS256"),
        jwt.encode({**claims, "iss": "other"}, key, algorithm="HS256"),
        jwt.encode({**claims, "sub": str(uuid4())}, key, algorithm="HS256"),
        jwt.encode(claims, key, algorithm="HS512"),
    ]:
        response = client.get("/api/auth/me", headers=auth(invalid))
        assert response.status_code == 401 and invalid not in response.text


def test_limits_and_eval_budget(client):
    for budget in [-1, False, "500", 1.5]:
        assert (
            client.post("/api/eval/token", json={**EVAL, "budget": budget}).status_code
            == 422
        )
    for _ in range(16):
        client.post("/api/auth/login", json={"email": "bad", "password": "wrong"})
    for _ in range(4):
        client.post("/api/auth/login", json={})
    denied = client.post("/api/auth/login", json={})
    assert denied.status_code == 429 and "retry-after" in denied.headers
    assert evaluation(client)


def test_expired_account_with_live_token(client, db):
    token = evaluation(client)
    account = authenticate(db, client.app.state.settings, token)
    account.created_at = datetime.now(UTC) - timedelta(hours=2)
    account.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db.flush()
    assert client.get("/api/profile", headers=auth(token)).status_code == 401


def test_log_redaction(capsys, client):
    response = client.post("/api/auth/signup", json=SIGNUP)
    token = response.json()["token"]
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 200
    logs = capsys.readouterr().err
    assert "request" in logs
    for secret in (token, SIGNUP["password"], "$argon2id$", SIGNUP["email"]):
        assert secret not in logs
