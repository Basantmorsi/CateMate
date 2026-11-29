"""Input rules from T1 for cats (F1) and messages.

Each limit is tested on both sides of its boundary.
"""
import pytest
from fastapi.testclient import TestClient


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


# --- Cats (F1) ---

def _cat_payload(breed_id, **overrides):
    payload = {"name": "Milo", "age": 2, "breed_id": breed_id, "gender": "MALE", "color": "Gray", "notes": "Indoor cat."}
    payload.update(overrides)
    return payload


@pytest.fixture
def owner_with_breed(make_owner, make_breed, token_for):
    owner = make_owner()
    return token_for(owner.id), make_breed().id


@pytest.mark.parametrize("field, value, status", [
    ("name", "", 422),
    ("name", "   ", 422),
    ("name", "M", 201),
    ("name", "x" * 50, 201),
    ("name", "x" * 51, 422),
    ("color", "", 422),
    ("color", "x" * 30, 201),
    ("color", "x" * 31, 422),
    ("age", -1, 422),
    ("age", 0, 201),
    ("age", 40, 201),
    ("age", 41, 422),
    ("notes", "x" * 500, 201),
    ("notes", "x" * 501, 422),
    ("notes", None, 201),
])
def test_create_cat_limits(client: TestClient, owner_with_breed, field, value, status):
    token, breed_id = owner_with_breed
    response = client.post("/cats/", headers=_auth(token), json=_cat_payload(breed_id, **{field: value}))
    assert response.status_code == status


def test_create_cat_trims_name_and_colour(client: TestClient, owner_with_breed):
    token, breed_id = owner_with_breed
    data = client.post("/cats/", headers=_auth(token), json=_cat_payload(breed_id, name=" Milo ", color=" Gray ")).json()
    assert (data["name"], data["color"]) == ("Milo", "Gray")


@pytest.mark.parametrize("field, value, status", [
    ("name", "", 422),
    ("name", "x" * 51, 422),
    ("color", "   ", 422),
    ("age", -2, 422),
    ("age", 41, 422),
    ("notes", "x" * 501, 422),
    ("name", None, 422),
    ("age", None, 422),
    ("color", None, 422),
    ("breed_id", None, 422),
    ("gender", None, 422),
    ("notes", None, 200),
    ("age", 40, 200),
])
def test_update_cat_limits(client: TestClient, owner_with_breed, field, value, status):
    token, breed_id = owner_with_breed
    cat_id = client.post("/cats/", headers=_auth(token), json=_cat_payload(breed_id)).json()["id"]
    response = client.patch(f"/cats/{cat_id}", headers=_auth(token), json={field: value})
    assert response.status_code == status


# --- Messages ---

@pytest.fixture
def two_owners(make_owner, token_for):
    sender = make_owner()
    recipient = make_owner()
    return token_for(sender.id), recipient.id


@pytest.mark.parametrize("content, status", [
    ("", 422),
    ("   \n  ", 422),
    ("Hi", 201),
    ("x" * 2000, 201),
    ("x" * 2001, 422),
])
def test_message_length(client: TestClient, two_owners, content, status):
    token, recipient_id = two_owners
    response = client.post("/messages/", headers=_auth(token), json={"recipient_id": recipient_id, "content": content})
    assert response.status_code == status


def test_message_is_trimmed(client: TestClient, two_owners):
    token, recipient_id = two_owners
    response = client.post("/messages/", headers=_auth(token), json={"recipient_id": recipient_id, "content": "  Hello!  "})
    assert response.json()["content"] == "Hello!"
