import pytest
from django.test import Client


@pytest.mark.parametrize("url", ["/", "/poveritelnost/"])
def test_public_pages_ok(client, url):
    response = client.get(url)
    assert response.status_code == 200
    assert 'lang="bg"' in response.content.decode()


def test_unknown_url_is_bulgarian_404(client):
    response = client.get("/nqma-takava/")
    assert response.status_code == 404
    assert "Страницата не е намерена" in response.content.decode()


def test_media_has_no_url(client):
    assert client.get("/media/x.jpg").status_code == 404


def test_privacy_stub_text(client):
    assert "ще бъде предоставен от компанията" in client.get("/poveritelnost/").content.decode()


def test_csrf_no_cookie_message():
    client = Client(enforce_csrf_checks=True)
    response = client.post("/admin/login/", {"username": "a", "password": "b"})
    body = response.content.decode()
    assert response.status_code == 403
    assert "разрешете бисквитките" in body
    assert "Forbidden" not in body
    assert "CSRF verification failed" not in body


def test_csrf_bad_token_message():
    client = Client(enforce_csrf_checks=True)
    client.cookies["csrftoken"] = "a" * 32
    response = client.post(
        "/admin/login/", {"username": "a", "password": "b", "csrfmiddlewaretoken": "wrong"}
    )
    body = response.content.decode()
    assert response.status_code == 403
    assert "презаредете" in body
    assert "разрешете бисквитките" not in body
    assert "Forbidden" not in body
