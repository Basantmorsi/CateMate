import pytest
from fastapi.testclient import TestClient
from jose import jwt

from CateMate.utils import auth


def test_missing_secret_key_stops_the_app(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY is not set"):
        auth.load_secret_key()


def test_empty_secret_key_is_treated_as_missing(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "")
    with pytest.raises(RuntimeError):
        auth.load_secret_key()


def test_secret_key_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "from-the-environment")
    assert auth.load_secret_key() == "from-the-environment"


def test_the_old_hardcoded_key_is_not_in_the_code():
    source = open(auth.__file__).read()
    assert "fb23225bb900" not in source


def test_token_signed_with_another_key_is_rejected(client: TestClient, token):
    forged = jwt.encode({"sub": "1"}, "some-other-key", algorithm=auth.ALGORITHM)
    response = client.get("/owners/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401
    # while a token made with the app's own key works
    ok = client.get("/owners/me", headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200
