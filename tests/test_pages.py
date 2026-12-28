import pytest
from django.test import Client


@pytest.mark.parametrize("url", ["/", "/poveritelnost/", "/kontakti/", "/socialni-mrezhi/"])
def test_public_pages_ok(client, db, url):
    response = client.get(url)
    assert response.status_code == 200
    assert 'lang="bg"' in response.content.decode()


def test_unknown_url_is_bulgarian_404(client):
    response = client.get("/nqma-takava/")
    assert response.status_code == 404
    assert "Страницата не е намерена" in response.content.decode()


def test_media_has_no_url(client):
    assert client.get("/media/x.jpg").status_code == 404


HEADINGS = [
    "Кой отговаря за данните",
    "Какви данни събираме",
    "Защо и на какво основание",
    "Снимки, включително на деца",
    "Колко време ги пазим",
    "Кой вижда данните",
    "Бисквитки",
    "Вашите права",
    "Контакти",
]


def test_privacy_page_structure_and_settings_values(client, settings):
    settings.DRAFT_RETENTION_HOURS = 7
    settings.CLOSED_ORDER_RETENTION_DAYS = 123
    settings.SESSION_COOKIE_NAME = "my_session"
    settings.CSRF_COOKIE_NAME = "my_csrf"
    body = client.get("/poveritelnost/").content.decode()
    for heading in HEADINGS:
        assert f"<h2>{heading}</h2>" in body
    assert "след 7 часа" in body and "123 дни след затварянето" in body
    assert "my_session" in body and "my_csrf" in body
    assert "info@example.com" in body and "Фотостудио" in body  # site.toml
    assert 'class="placeholder"' in body and "фирмата/юрист" in body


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


@pytest.mark.django_db
def test_home_lists_active_services_in_order(client):
    from orders.models import Service

    Service.objects.all().delete()
    Service.objects.create(name="Втора услуга", position=2)
    Service.objects.create(name="Първа услуга", position=1)
    Service.objects.create(name="Скрита услуга", position=0, is_active=False)
    body = client.get("/").content.decode()
    assert body.index("Първа услуга") < body.index("Втора услуга")
    assert "Скрита услуга" not in body
    assert "Цени по запитване" in body and "/porachka/" in body


def test_contacts_page_has_links_and_hours(client, settings):
    from pages.site_config import load

    site = load(settings.SITE_CONFIG_PATH)
    body = client.get("/kontakti/").content.decode()
    assert f'href="tel:{site["phone"].replace(" ", "")}"' in body
    assert f'href="mailto:{site["email"]}"' in body
    assert site["hours"][0] in body
    assert f'href="{site["map_url"]}" rel="noopener"' in body


def test_footer_has_social_buttons_and_links(client, settings):
    from pages.site_config import load

    body = client.get("/poveritelnost/").content.decode()
    for net in load(settings.SITE_CONFIG_PATH)["social"]:
        assert net["label"] in body
    assert "/kontakti/" in body and "/socialni-mrezhi/" in body


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Фотостудио", "във Фотостудио"),
        ("Видео", "във Видео"),
        ("вили", "във вили"),
        ("Арт", "в Арт"),
        ("Студио Х", "в Студио Х"),
    ],
)
def test_home_greeting_preposition(name, expected):
    from pages.templatetags.bg import in_place

    assert in_place(name) == expected


@pytest.mark.django_db
def test_home_greeting_uses_site_name(client):
    assert "Добре дошли във Фотостудио" in client.get("/").content.decode()
