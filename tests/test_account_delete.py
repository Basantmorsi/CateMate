"""Deleting my account: personal data is wiped and the owner row stays as an
empty "Deleted account" placeholder, so its id is never reused and the other
owners keep their conversations. Cats (with every photo, in Cloudinary and the
database) and likes are deleted."""
import cloudinary.exceptions
import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

import CateMate.routers.cats as cats_router
from CateMate.models.cat import Cat
from CateMate.models.catphoto import CatPhoto
from CateMate.models.like import Like
from CateMate.models.message import Message
from CateMate.models.owner import Owner
from CateMate.utils.hashing import hash_password

PASSWORD = "password123"


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _delete_account(client, token, password=PASSWORD):
    return client.request("DELETE", "/owners/me", headers=_auth(token), json={"password": password})


@pytest.fixture
def cloudinary_deletes(monkeypatch):
    """Fake Cloudinary delete: records each public_id; set `fail_on` to make one fail."""
    calls = {"deleted": [], "fail_on": None}

    def fake_delete(public_id):
        if public_id == calls["fail_on"]:
            raise cloudinary.exceptions.Error("Socket error: timed out")
        calls["deleted"].append(public_id)

    monkeypatch.setattr(cats_router, "delete_image", fake_delete)
    return calls


@pytest.fixture
def account(session, make_owner, make_breed, make_cat, token_for):
    """An owner with 2 cats (3 photos), who liked someone else's cat, and a
    conversation with that other owner; the other owner liked one of their cats."""
    me = make_owner(email="leaving@example.com", name="Leaving")
    me.password = hash_password(PASSWORD)
    me.phone_number, me.bio, me.age = "+49 89 1234567", "Cat lover", 30
    me.latitude, me.longitude = 48.14, 11.58
    other = make_owner(email="staying@example.com", name="Staying")
    breed = make_breed()
    cat_a = make_cat(owner_id=me.id, breed_id=breed.id, name="Milo")
    cat_b = make_cat(owner_id=me.id, breed_id=breed.id, name="Luna")
    others_cat = make_cat(owner_id=other.id, breed_id=breed.id, name="Felix")
    for cat, n in ((cat_a, 1), (cat_a, 2), (cat_b, 3)):
        session.add(CatPhoto(cat_id=cat.id, file_path=f"https://res.cloudinary.com/demo/{n}.png", public_id=f"cats/{cat.id}/{n}"))
    session.add(Like(owner_id=me.id, cat_id=others_cat.id))
    session.add(Like(owner_id=other.id, cat_id=cat_a.id))
    session.add(Message(sender_id=other.id, recipient_id=me.id, cat_id=cat_a.id, content="Is Milo available?"))
    session.add(Message(sender_id=me.id, recipient_id=other.id, content="Yes, he is!"))
    session.add(me)
    session.commit()
    return {
        "me_id": me.id, "other": other, "others_cat_id": others_cat.id,
        "cat_ids": [cat_a.id, cat_b.id], "token": token_for(me.id), "other_token": token_for(other.id),
    }


def _rows(session, model, **where):
    query = select(model)
    for field, value in where.items():
        query = query.where(getattr(model, field) == value)
    return session.exec(query).all()


# --- What is deleted, wiped and kept ---

def test_delete_account_wipes_personal_data_and_keeps_a_placeholder(client: TestClient, session, account, cloudinary_deletes):
    assert _delete_account(client, account["token"]).status_code == 204
    session.expire_all()
    me = session.get(Owner, account["me_id"])
    assert me is not None, "the row stays so the id is never reused"
    assert me.deleted_at is not None
    assert me.name == "Deleted account"
    assert me.email == f"deleted-{me.id}@deleted.invalid"
    assert (me.phone_number, me.bio, me.age, me.latitude, me.longitude) == (None, None, None, None, None)
    assert me.gender == "prefer_not_to_say"
    # the old password no longer matches anything
    from CateMate.utils.hashing import verify_password
    assert not verify_password(PASSWORD, me.password)


def test_delete_account_removes_cats_with_every_photo_and_all_likes(client: TestClient, session, account, cloudinary_deletes):
    _delete_account(client, account["token"])
    session.expire_all()
    a, b = account["cat_ids"]
    assert _rows(session, Cat, owner_id=account["me_id"]) == []
    assert _rows(session, CatPhoto, cat_id=a) == [] and _rows(session, CatPhoto, cat_id=b) == []
    assert sorted(cloudinary_deletes["deleted"]) == sorted([f"cats/{a}/1", f"cats/{a}/2", f"cats/{b}/3"])
    assert _rows(session, Like, owner_id=account["me_id"]) == []  # likes I gave
    assert _rows(session, Like, cat_id=a) == []                    # likes on my cats
    # the other owner's cat is untouched
    assert session.get(Cat, account["others_cat_id"]) is not None


def test_delete_account_keeps_messages_for_the_other_owner(client: TestClient, session, account, cloudinary_deletes):
    _delete_account(client, account["token"])
    inbox = client.get("/messages/", headers=_auth(account["other_token"])).json()
    assert sorted(m["content"] for m in inbox) == ["Is Milo available?", "Yes, he is!"]
    # the message about the deleted cat no longer points at it
    about_milo = next(m for m in inbox if m["content"] == "Is Milo available?")
    assert about_milo["cat_id"] is None
    # the other owner sees the name "Deleted account" and that it was deleted
    owners = client.get("/owners/", headers=_auth(account["other_token"])).json()
    gone = next(o for o in owners if o["id"] == account["me_id"])
    assert gone == {"id": account["me_id"], "name": "Deleted account", "deleted": True}


# --- Afterwards ---

def test_old_token_and_old_login_stop_working(client: TestClient, account, cloudinary_deletes):
    _delete_account(client, account["token"])
    assert client.get("/owners/me", headers=_auth(account["token"])).status_code == 401
    login = client.post("/owners/login", data={"username": "leaving@example.com", "password": PASSWORD})
    assert login.status_code == 401


def test_email_can_be_registered_again(client: TestClient, account, cloudinary_deletes):
    _delete_account(client, account["token"])
    response = client.post("/owners/register", json={
        "name": "Back Again", "email": "leaving@example.com", "password": "newpassword1", "city_id": 1,
    })
    assert response.status_code == 201
    assert response.json()["id"] != account["me_id"]


def test_messaging_a_deleted_account_410(client: TestClient, account, cloudinary_deletes):
    _delete_account(client, account["token"])
    response = client.post("/messages/", headers=_auth(account["other_token"]),
                           json={"recipient_id": account["me_id"], "content": "Hello?"})
    assert response.status_code == 410
    assert response.json()["detail"] == "This account was deleted"


# --- Refused, nothing deleted ---

def test_wrong_password_400_deletes_nothing(client: TestClient, session, account, cloudinary_deletes):
    response = _delete_account(client, account["token"], password="wrong-password")
    assert response.status_code == 400
    assert response.json()["detail"] == "Password is incorrect"
    session.expire_all()
    assert session.get(Owner, account["me_id"]).deleted_at is None
    assert len(_rows(session, Cat, owner_id=account["me_id"])) == 2
    assert cloudinary_deletes["deleted"] == []


def test_delete_account_requires_login(client: TestClient, account, cloudinary_deletes):
    response = client.request("DELETE", "/owners/me", json={"password": PASSWORD})
    assert response.status_code == 401
    assert cloudinary_deletes["deleted"] == []


def test_cloudinary_failure_keeps_the_account_and_retry_finishes(client: TestClient, session, account, cloudinary_deletes):
    a, b = account["cat_ids"]
    cloudinary_deletes["fail_on"] = f"cats/{b}/3"
    response = _delete_account(client, account["token"])
    assert response.status_code == 502
    session.expire_all()
    me = session.get(Owner, account["me_id"])
    assert me.deleted_at is None and me.email == "leaving@example.com"
    # the cat whose photo failed is still there with that photo
    assert session.get(Cat, b) is not None
    assert [p.public_id for p in _rows(session, CatPhoto, cat_id=b)] == [f"cats/{b}/3"]

    cloudinary_deletes["fail_on"] = None
    assert _delete_account(client, account["token"]).status_code == 204
    session.expire_all()
    assert session.get(Owner, account["me_id"]).deleted_at is not None
    assert _rows(session, Cat, owner_id=account["me_id"]) == []
    assert sorted(cloudinary_deletes["deleted"]) == sorted([f"cats/{a}/1", f"cats/{a}/2", f"cats/{b}/3"])


def test_deleted_account_id_is_not_reused(client: TestClient, session, make_owner, token_for, cloudinary_deletes):
    # SQLite gives a new row the highest free id. The placeholder row keeps the
    # newest id taken, so a new account can't get it, and a token for the
    # deleted account can never open someone else's account.
    make_owner()  # seeds city 1
    newest = make_owner(email="newest@example.com")
    newest.password = hash_password(PASSWORD)
    session.add(newest)
    session.commit()
    token = token_for(newest.id)
    assert _delete_account(client, token).status_code == 204

    new = client.post("/owners/register", json={
        "name": "Newcomer", "email": "newcomer@example.com", "password": "password123", "city_id": 1,
    }).json()
    assert new["id"] > newest.id
    assert client.get("/owners/me", headers=_auth(token)).status_code == 401
