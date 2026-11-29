"""Input rules from T1 for owners: email, name, age, bio and phone.

Each limit is tested on both sides of its boundary.
"""
import pytest
from fastapi.testclient import TestClient


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _register(client, make_owner, **overrides):
    make_owner()  # seeds a city with id 1
    payload = {
        "name": "New Owner",
        "email": "new@test.com",
        "password": "password123",
        "gender": "female",
        "age": 30,
        "city_id": 1,
        "allow_message_from": "Everyone",
    }
    payload.update(overrides)
    return client.post("/owners/register", json=payload)


def _login(client, email, password="password123"):
    return client.post("/owners/login", data={"username": email, "password": password})


# --- Email ---

@pytest.mark.parametrize("email", ["not-an-email", "anna@", "@example.com", "anna example@test.com", ""])
def test_register_invalid_email_422(client: TestClient, make_owner, email):
    assert _register(client, make_owner, email=email).status_code == 422


def test_register_saves_email_in_lower_case(client: TestClient, make_owner):
    response = _register(client, make_owner, email="  Anna.Mueller@Example.COM ")
    assert response.status_code == 201
    assert response.json()["email"] == "anna.mueller@example.com"


def test_login_ignores_email_case(client: TestClient, make_owner):
    _register(client, make_owner, email="anna@example.com")
    assert _login(client, "ANNA@Example.com").status_code == 200
    assert _login(client, " anna@example.com ").status_code == 200


def test_login_works_for_an_old_mixed_case_email(client: TestClient, make_owner):
    # Accounts created before the rule may still have capitals in the database.
    make_owner(email="PostmanUser@gmail.com")
    response = client.post("/owners/login", data={"username": "postmanuser@gmail.com", "password": "pass123"})
    assert response.status_code == 200


def test_register_email_differing_only_in_case_409(client: TestClient, make_owner):
    make_owner(email="PostmanUser@gmail.com")
    assert _register(client, make_owner, email="postmanuser@gmail.com").status_code == 409


# --- Owner fields on register ---

@pytest.mark.parametrize("name, status", [("", 422), ("   ", 422), ("A", 201), ("x" * 100, 201), ("x" * 101, 422)])
def test_register_name_limits(client: TestClient, make_owner, name, status):
    assert _register(client, make_owner, name=name).status_code == status


def test_register_name_is_trimmed(client: TestClient, make_owner):
    assert _register(client, make_owner, name="  Anna  ").json()["name"] == "Anna"


@pytest.mark.parametrize("age, status", [(17, 422), (18, 201), (120, 201), (121, 422), (-5, 422), (None, 201)])
def test_register_age_limits(client: TestClient, make_owner, age, status):
    assert _register(client, make_owner, age=age).status_code == status


@pytest.mark.parametrize("bio, status", [("x" * 500, 201), ("x" * 501, 422)])
def test_register_bio_limit(client: TestClient, make_owner, bio, status):
    assert _register(client, make_owner, bio=bio).status_code == status


@pytest.mark.parametrize("phone, status", [
    ("+49 (89) 123-4567", 201),
    ("", 201),
    ("1" * 30, 201),
    ("1" * 31, 422),
    ("call me", 422),
    ("+49 89 12#34", 422),
])
def test_register_phone_rules(client: TestClient, make_owner, phone, status):
    assert _register(client, make_owner, phone_number=phone).status_code == status


def test_register_phone_error_is_readable(client: TestClient, make_owner):
    detail = _register(client, make_owner, phone_number="call me").json()["detail"]
    assert "digits, spaces, +, -, ( and )" in detail[0]["msg"]


# --- Owner fields on profile edit ---

@pytest.mark.parametrize("field, value, status", [
    ("bio", "x" * 500, 200),
    ("bio", "x" * 501, 422),
    ("phone_number", "+49 89 1234567", 200),
    ("phone_number", "call me", 422),
    ("phone_number", "1" * 31, 422),
    ("name", "   ", 422),
])
def test_profile_edit_limits(client: TestClient, token, field, value, status):
    assert client.patch("/owners/me", headers=_auth(token), json={field: value}).status_code == status
