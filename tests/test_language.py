import pytest
from django.http import HttpRequest
from django.views import defaults

ENGLISH = ["Log in", "Django administration", "Username", "Forbidden", "Bad Request", "Not Found"]


def assert_bulgarian(body):
    assert 'lang="bg"' in body
    for text in ENGLISH:
        assert text not in body


@pytest.mark.parametrize(
    "url",
    [
        "/",
        "/poveritelnost/",
        "/kontakti/",
        "/socialni-mrezhi/",
        "/porachka/",
        "/admin/login/",
        "/nqma/",
    ],
)
def test_english_browser_still_gets_bulgarian(client, db, url):
    response = client.get(url, headers={"accept-language": "en"})
    body = response.content.decode()
    assert_bulgarian(body)
    if url == "/admin/login/":
        assert "Вход" in body


@pytest.mark.parametrize(
    "handler", [defaults.bad_request, defaults.permission_denied, defaults.page_not_found]
)
def test_error_handlers_are_bulgarian(handler):
    request = HttpRequest()
    request.method = "GET"
    request.path = "/x/"
    response = handler(request, Exception())
    assert_bulgarian(response.content.decode())


def test_rate_limit_page_is_bulgarian(client, settings):
    settings.RATE_LIMITS = {"/porachka/": ("upload", 0, 60)}
    response = client.post("/porachka/", headers={"accept-language": "en"})
    assert response.status_code == 429
    assert_bulgarian(response.content.decode())
    assert "Too Many" not in response.content.decode()


def test_server_error_is_bulgarian():
    response = defaults.server_error(HttpRequest())
    assert response.status_code == 500
    assert_bulgarian(response.content.decode())


def test_no_locale_middleware(settings):
    assert "django.middleware.locale.LocaleMiddleware" not in settings.MIDDLEWARE
