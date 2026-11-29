import cloudinary.exceptions
import pytest
from fastapi.testclient import TestClient
from sqlmodel import select

import CateMate.routers.cats as cats_router
from CateMate.models.catphoto import CatPhoto

PNG = ("milo.png", b"\x89PNG fake image bytes", "image/png")


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def cloudinary_calls(monkeypatch):
    """Replace Cloudinary with fakes; tests set `upload_error` / `delete_error` to simulate failures."""
    calls = {"uploads": 0, "deleted": [], "upload_error": None, "delete_error": None}

    def fake_upload(file, folder):
        calls["uploads"] += 1
        if calls["upload_error"]:
            raise calls["upload_error"]
        return {"secure_url": "https://res.cloudinary.com/demo/milo.png", "public_id": f"{folder}/milo"}

    def fake_delete(public_id):
        if calls["delete_error"]:
            raise calls["delete_error"]
        calls["deleted"].append(public_id)

    monkeypatch.setattr(cats_router, "upload_image", fake_upload)
    monkeypatch.setattr(cats_router, "delete_image", fake_delete)
    return calls


@pytest.fixture
def my_cat(make_owner, make_breed, make_cat, token_for):
    owner = make_owner()
    cat = make_cat(owner_id=owner.id, breed_id=make_breed().id)
    return cat, token_for(owner.id)


def _photos(session, cat_id):
    return session.exec(select(CatPhoto).where(CatPhoto.cat_id == cat_id)).all()


def _add_photo(session, cat_id):
    photo = CatPhoto(cat_id=cat_id, file_path="https://res.cloudinary.com/demo/old.png", public_id="old")
    session.add(photo)
    session.commit()
    session.refresh(photo)
    return photo


# --- Upload ---

def test_upload_saves_photo(client: TestClient, session, my_cat, cloudinary_calls):
    cat, token = my_cat
    response = client.post(f"/cats/{cat.id}/images", headers=_auth(token), files={"image": PNG})
    assert response.status_code == 201
    assert response.json()["file_path"] == "https://res.cloudinary.com/demo/milo.png"
    assert len(_photos(session, cat.id)) == 1


def test_upload_non_image_400_without_calling_cloudinary(client: TestClient, session, my_cat, cloudinary_calls):
    cat, token = my_cat
    response = client.post(f"/cats/{cat.id}/images", headers=_auth(token),
                           files={"image": ("notes.txt", b"hello", "text/plain")})
    assert response.status_code == 400
    assert response.json()["detail"] == "Only image files can be uploaded."
    assert cloudinary_calls["uploads"] == 0
    assert _photos(session, cat.id) == []


def test_upload_limit_is_10_mb():
    assert cats_router.MAX_PHOTO_BYTES == 10 * 1024 * 1024


def test_upload_too_large_413_without_calling_cloudinary(client: TestClient, session, my_cat, cloudinary_calls, monkeypatch):
    # A small limit keeps the test fast; the real limit is checked above.
    monkeypatch.setattr(cats_router, "MAX_PHOTO_BYTES", 10)
    cat, token = my_cat
    response = client.post(f"/cats/{cat.id}/images", headers=_auth(token),
                           files={"image": ("big.png", b"x" * 11, "image/png")})
    assert response.status_code == 413
    assert response.json()["detail"] == "Photo is too large (max 10 MB)."
    assert cloudinary_calls["uploads"] == 0


def test_upload_file_rejected_by_cloudinary_400(client: TestClient, session, my_cat, cloudinary_calls):
    cloudinary_calls["upload_error"] = cloudinary.exceptions.BadRequest("Invalid image file")
    cat, token = my_cat
    response = client.post(f"/cats/{cat.id}/images", headers=_auth(token), files={"image": PNG})
    assert response.status_code == 400
    assert response.json()["detail"] == "This file isn't a supported image."
    assert _photos(session, cat.id) == []


@pytest.mark.parametrize("error", [
    cloudinary.exceptions.AuthorizationRequired("Invalid Signature abc. String to sign - 'folder=x'"),
    cloudinary.exceptions.NotAllowed("missing permissions"),
    cloudinary.exceptions.Error("Socket error: timed out"),
])
def test_upload_cloudinary_failure_502_with_short_message(client: TestClient, session, my_cat, cloudinary_calls, error):
    cloudinary_calls["upload_error"] = error
    cat, token = my_cat
    response = client.post(f"/cats/{cat.id}/images", headers=_auth(token), files={"image": PNG})
    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail == "Couldn't save the photo right now. Please try again later."
    assert "Signature" not in detail
    assert _photos(session, cat.id) == []


def test_upload_db_failure_removes_uploaded_file(client: TestClient, session, my_cat, cloudinary_calls, monkeypatch):
    cat, token = my_cat

    def failing_commit():
        raise RuntimeError("database is locked")

    monkeypatch.setattr(session, "commit", failing_commit)
    response = client.post(f"/cats/{cat.id}/images", headers=_auth(token), files={"image": PNG})
    assert response.status_code == 500
    assert cloudinary_calls["deleted"] == [f"catemate/cats/{cat.id}/milo"]


def test_upload_requires_auth(client: TestClient, my_cat, cloudinary_calls):
    cat, _ = my_cat
    assert client.post(f"/cats/{cat.id}/images", files={"image": PNG}).status_code == 401
    assert cloudinary_calls["uploads"] == 0


def test_upload_to_someone_elses_cat_403(client: TestClient, my_cat, make_owner, token_for, cloudinary_calls):
    cat, _ = my_cat
    other = make_owner()
    response = client.post(f"/cats/{cat.id}/images", headers=_auth(token_for(other.id)), files={"image": PNG})
    assert response.status_code == 403
    assert cloudinary_calls["uploads"] == 0


# --- Delete ---

def test_delete_photo(client: TestClient, session, my_cat, cloudinary_calls):
    cat, token = my_cat
    photo = _add_photo(session, cat.id)
    response = client.delete(f"/cats/{cat.id}/images/{photo.id}", headers=_auth(token))
    assert response.status_code == 204
    assert cloudinary_calls["deleted"] == ["old"]
    assert _photos(session, cat.id) == []


def test_delete_cloudinary_failure_502_keeps_photo(client: TestClient, session, my_cat, cloudinary_calls):
    cloudinary_calls["delete_error"] = cloudinary.exceptions.Error("Socket error: timed out")
    cat, token = my_cat
    photo = _add_photo(session, cat.id)
    response = client.delete(f"/cats/{cat.id}/images/{photo.id}", headers=_auth(token))
    assert response.status_code == 502
    assert response.json()["detail"] == "Couldn't delete the photo right now. Please try again later."
    assert [p.id for p in _photos(session, cat.id)] == [photo.id]


def test_delete_requires_auth(client: TestClient, session, my_cat, cloudinary_calls):
    cat, _ = my_cat
    photo = _add_photo(session, cat.id)
    assert client.delete(f"/cats/{cat.id}/images/{photo.id}").status_code == 401
    assert len(_photos(session, cat.id)) == 1


def test_delete_someone_elses_photo_403(client: TestClient, session, my_cat, make_owner, token_for, cloudinary_calls):
    cat, _ = my_cat
    photo = _add_photo(session, cat.id)
    other = make_owner()
    response = client.delete(f"/cats/{cat.id}/images/{photo.id}", headers=_auth(token_for(other.id)))
    assert response.status_code == 403
    assert cloudinary_calls["deleted"] == []
