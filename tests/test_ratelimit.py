from pathlib import Path
from unittest import mock

import pytest
from django.core.cache import cache
from django.test import Client

from orders.models import Order, Photo
from tests import images
from tests.test_order_form import URL, valid  # noqa: F401  (fixture)

REVIEW = "/porachka/pregled/"


def media_files(settings):
    return [f for f in Path(settings.MEDIA_ROOT).rglob("*") if f.is_file()]


@pytest.mark.django_db
def test_nth_passes_and_next_gets_429_with_nothing_saved(client, settings, valid):  # noqa: F811
    settings.RATE_LIMITS = {URL: ("upload", 2, 3600)}
    assert client.post(URL, valid()).status_code == 302
    assert client.post(URL, valid()).status_code == 302  # edit mode, still the 2nd request
    orders, photos = Order.objects.count(), Photo.objects.count()
    files = len(media_files(settings))
    response = Client().post(URL, valid())  # other session, same IP: shares the counter
    assert response.status_code == 429
    assert "Твърде много опити" in response.content.decode()
    assert 0 < int(response["Retry-After"]) <= 3600
    assert (Order.objects.count(), Photo.objects.count()) == (orders, photos)
    assert len(media_files(settings)) == files


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path,scope",
    [
        (URL, "upload"),
        (REVIEW, "upload"),
        ("/porachka/izprati/", "send"),
        ("/admin/login/", "login"),
    ],
)
def test_every_limited_path(client, settings, path, scope):
    settings.RATE_LIMITS = {path: (scope, 1, 3600)}
    assert client.post(path).status_code != 429
    assert client.post(path).status_code == 429


@pytest.mark.django_db
def test_defaults_match_the_plan(settings):
    assert settings.RATE_LIMITS["/porachka/"][1:] == (30, 3600)
    assert settings.RATE_LIMITS["/porachka/izprati/"][1:] == (10, 3600)
    assert settings.RATE_LIMITS["/admin/login/"][1:] == (10, 900)


@pytest.mark.django_db
def test_gets_and_other_ips_are_not_limited(client, settings):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600)}
    assert client.post(URL).status_code == 200  # form error, counted
    assert client.post(URL).status_code == 429
    assert client.get(URL).status_code == 200
    assert client.get(URL).status_code == 200
    assert Client(REMOTE_ADDR="10.0.0.9").post(URL).status_code == 200


@pytest.mark.django_db
def test_x_forwarded_for_is_ignored(client, settings):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600)}
    client.post(URL)
    assert client.post(URL, headers={"x-forwarded-for": "1.2.3.4"}).status_code == 429


@pytest.mark.django_db
def test_window_resets(client, settings):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600)}
    with mock.patch("pages.ratelimit.time.time", return_value=7200.0):
        client.post(URL)
        assert client.post(URL).status_code == 429
    with mock.patch("pages.ratelimit.time.time", return_value=7200.0 + 3600):
        assert client.post(URL).status_code == 200


@pytest.mark.django_db
def test_over_limit_without_csrf_token_is_429_not_403(settings):
    settings.RATE_LIMITS = {URL: ("upload", 1, 3600)}
    strict = Client(enforce_csrf_checks=True)
    assert strict.post(URL).status_code == 403  # under the limit the CSRF check answers
    assert strict.post(URL).status_code == 429


def test_cache_is_cleared_between_tests():
    assert cache.get("rl:upload:127.0.0.1:0") is None
    cache.set("rl:upload:127.0.0.1:0", 5)  # the next test must not see it


def test_cache_is_cleared_between_tests_2():
    assert cache.get("rl:upload:127.0.0.1:0") is None


@pytest.mark.django_db
def test_new_order_deletes_only_own_draft(client, settings, valid):  # noqa: F811
    client.post(URL, valid())
    other = Client()
    other.post(URL, valid(photos=[images.jpeg()]))
    mine, theirs = Order.objects.order_by("pk")
    assert client.get("/porachka/nova/").status_code == 405
    response = client.post("/porachka/nova/")
    assert response.url == URL
    assert list(Order.objects.values_list("pk", flat=True)) == [theirs.pk]
    assert theirs.photos.count() == 1 and len(media_files(settings)) == 1
    assert 'name="name"' in client.get(URL).content.decode()
    assert "Имате незавършена" not in client.get(URL).content.decode()
    assert client.post("/porachka/nova/").url == URL  # no draft: only redirects
    assert Order.objects.filter(pk=theirs.pk).exists()


@pytest.mark.django_db
def test_new_order_link_on_edit_form_and_review(client, valid):  # noqa: F811
    client.post(URL, valid())
    for url in (URL, REVIEW):
        body = client.get(url).content.decode()
        assert "Започни нова поръчка" in body and 'action="/porachka/nova/"' in body
        assert 'data-confirm="Снимките' in body
    assert "Започни нова поръчка" not in Client().get(URL).content.decode()
