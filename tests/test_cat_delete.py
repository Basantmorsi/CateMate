"""Deleting a cat: the cat, every photo (in Cloudinary and the database) and its
likes go; messages stay but no longer point at the cat."""
import cloudinary.exceptions
import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

import CateMate.routers.cats as cats_router
import CateMate.utils.cloudinary as cloudinary_utils
from CateMate.models.cat import Cat
from CateMate.models.catphoto import CatPhoto
from CateMate.models.like import Like
from CateMate.models.message import Message


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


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
def cat_with_everything(session, make_owner, make_breed, make_cat, token_for):
    """A cat with 2 photos, a like from another owner and a message about it."""
    owner = make_owner()
    fan = make_owner()
    cat = make_cat(owner_id=owner.id, breed_id=make_breed().id, name="Milo")
    for n in (1, 2):
        session.add(CatPhoto(cat_id=cat.id, file_path=f"https://res.cloudinary.com/demo/{n}.png", public_id=f"cats/{cat.id}/{n}"))
    session.add(Like(owner_id=fan.id, cat_id=cat.id))
    session.add(Message(sender_id=fan.id, recipient_id=owner.id, cat_id=cat.id, content="Is Milo available?"))
    session.commit()
    return {"cat_id": cat.id, "owner": owner, "fan": fan, "token": token_for(owner.id)}


def _rows(session, model, **where):
    query = select(model)
    for field, value in where.items():
        query = query.where(getattr(model, field) == value)
    return session.exec(query).all()


def test_delete_cat_removes_cat_photos_and_likes_and_unlinks_messages(client: TestClient, session, cat_with_everything, cloudinary_deletes):
    cat_id = cat_with_everything["cat_id"]
    response = client.delete(f"/cats/{cat_id}", headers=_auth(cat_with_everything["token"]))
    assert response.status_code == 204

    session.expire_all()
    assert session.get(Cat, cat_id) is None
    # every photo is gone from Cloudinary and from the database
    assert sorted(cloudinary_deletes["deleted"]) == [f"cats/{cat_id}/1", f"cats/{cat_id}/2"]
    assert _rows(session, CatPhoto, cat_id=cat_id) == []
    assert _rows(session, Like, cat_id=cat_id) == []
    # the conversation stays, without the link to the cat
    messages = _rows(session, Message, content="Is Milo available?")
    assert len(messages) == 1 and messages[0].cat_id is None


def test_delete_cat_without_photos(client: TestClient, session, make_owner, make_breed, make_cat, token_for, cloudinary_deletes):
    owner = make_owner()
    cat = make_cat(owner_id=owner.id, breed_id=make_breed().id)
    assert client.delete(f"/cats/{cat.id}", headers=_auth(token_for(owner.id))).status_code == 204
    assert cloudinary_deletes["deleted"] == []


def test_delete_cat_requires_login(client: TestClient, session, cat_with_everything, cloudinary_deletes):
    cat_id = cat_with_everything["cat_id"]
    assert client.delete(f"/cats/{cat_id}").status_code == 401
    assert session.get(Cat, cat_id) is not None
    assert cloudinary_deletes["deleted"] == []


def test_delete_someone_elses_cat_403(client: TestClient, session, cat_with_everything, token_for, cloudinary_deletes):
    cat_id = cat_with_everything["cat_id"]
    other_token = token_for(cat_with_everything["fan"].id)
    assert client.delete(f"/cats/{cat_id}", headers=_auth(other_token)).status_code == 403
    assert session.get(Cat, cat_id) is not None
    assert cloudinary_deletes["deleted"] == []


def test_delete_missing_cat_404(client: TestClient, make_owner, token_for, cloudinary_deletes):
    owner = make_owner()
    assert client.delete("/cats/9999", headers=_auth(token_for(owner.id))).status_code == 404


def test_cloudinary_failure_keeps_cat_and_retry_finishes(client: TestClient, session, cat_with_everything, cloudinary_deletes):
    cat_id = cat_with_everything["cat_id"]
    token = cat_with_everything["token"]
    cloudinary_deletes["fail_on"] = f"cats/{cat_id}/2"

    response = client.delete(f"/cats/{cat_id}", headers=_auth(token))
    assert response.status_code == 502
    assert response.json()["detail"] == "Couldn't delete the cat's photos right now. Please try again later."
    session.expire_all()
    # the cat, its like and the photo Cloudinary still has are all kept
    assert session.get(Cat, cat_id) is not None
    assert [p.public_id for p in _rows(session, CatPhoto, cat_id=cat_id)] == [f"cats/{cat_id}/2"]
    assert len(_rows(session, Like, cat_id=cat_id)) == 1

    cloudinary_deletes["fail_on"] = None
    assert client.delete(f"/cats/{cat_id}", headers=_auth(token)).status_code == 204
    session.expire_all()
    assert session.get(Cat, cat_id) is None
    assert _rows(session, CatPhoto, cat_id=cat_id) == []
    assert sorted(cloudinary_deletes["deleted"]) == [f"cats/{cat_id}/1", f"cats/{cat_id}/2"]


def test_new_cat_reusing_the_id_inherits_nothing(client: TestClient, session, cat_with_everything, make_breed, cloudinary_deletes):
    # SQLite gives the next new row the highest free id, so a cat added after
    # deleting the newest one can get the same id.
    cat_id = cat_with_everything["cat_id"]
    token = cat_with_everything["token"]
    client.delete(f"/cats/{cat_id}", headers=_auth(token))
    new_cat = client.post("/cats/", headers=_auth(token), json={
        "name": "Newcomer", "age": 1, "breed_id": make_breed().id, "gender": "FEMALE", "color": "White",
    }).json()

    session.expire_all()
    assert _rows(session, CatPhoto, cat_id=new_cat["id"]) == []
    assert _rows(session, Like, cat_id=new_cat["id"]) == []
    assert _rows(session, Message, cat_id=new_cat["id"]) == []


# --- Messages about a cat that does not exist ---

def test_message_about_a_missing_cat_404(client: TestClient, make_owner, token_for):
    sender, recipient = make_owner(), make_owner()
    response = client.post("/messages/", headers=_auth(token_for(sender.id)),
                           json={"recipient_id": recipient.id, "content": "Hi", "cat_id": 9999})
    assert response.status_code == 404
    assert response.json()["detail"] == "Cat not found"


# --- Cloudinary helper: only a confirmed delete counts ---

@pytest.mark.parametrize("answer", [{"result": "ok"}, {"result": "not found"}])
def test_delete_image_accepts_deleted_or_already_gone(monkeypatch, answer):
    monkeypatch.setattr(cloudinary_utils.cloudinary.uploader, "destroy", lambda public_id: answer)
    cloudinary_utils.delete_image("cats/1/a")  # no error


@pytest.mark.parametrize("answer", [{"result": "error"}, {}, None])
def test_delete_image_raises_when_cloudinary_did_not_delete(monkeypatch, answer):
    monkeypatch.setattr(cloudinary_utils.cloudinary.uploader, "destroy", lambda public_id: answer)
    with pytest.raises(cloudinary.exceptions.Error):
        cloudinary_utils.delete_image("cats/1/a")
