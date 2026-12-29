import subprocess
import sys
from pathlib import Path

import pytest
import qrcode
from django.core.exceptions import ImproperlyConfigured
from qrcode.image.svg import SvgPathFillImage

from pages import site_config

ROOT = Path(__file__).resolve().parent.parent
BASE = """
name = "Тест"
phone = "+359 111 222"
email = "t@example.com"
address = "Тест 1"
hours = ["Пон: 10-18"]
map_url = "https://maps.example.com/x"
"""
NET = '\n[[social]]\nkey = "{key}"\nlabel = "{label}"\nurl = "{url}"\n'


@pytest.fixture
def toml(tmp_path, settings):
    def make(text=BASE, *nets):
        path = tmp_path / "site.toml"
        path.write_text(text + "".join(NET.format(**n) for n in nets))
        settings.SITE_CONFIG_PATH = path
        site_config.load.cache_clear()
        return path

    yield make
    site_config.load.cache_clear()


def net(key="mastodon", url="https://social.example.com/me", label="Mastodon"):
    return {"key": key, "label": label, "url": url}


def test_real_site_toml_is_valid():
    assert site_config.load(ROOT / "site.toml")["social"]


def test_new_network_needs_no_code_change(client, toml, db):
    toml(BASE, net())
    assert "Mastodon" in client.get("/").content.decode()
    assert "Mastodon" in client.get("/socialni-mrezhi/").content.decode()
    response = client.get("/qr/mastodon.svg")
    expected = qrcode.make("https://social.example.com/me", image_factory=SvgPathFillImage)
    assert response["Content-Type"] == "image/svg+xml"
    assert response.content == expected.to_string()
    assert response["Cache-Control"] == "public, max-age=86400"


def test_unknown_qr_key_is_404(client, toml):
    toml(BASE, net())
    assert client.get("/qr/nqma.svg").status_code == 404
    assert client.post("/qr/mastodon.svg").status_code == 405


@pytest.mark.parametrize(
    ("nets", "text", "named"),
    [
        ((), BASE.replace('phone = "+359 111 222"\n', ""), "phone"),
        ((), BASE.replace('email = "t@example.com"', 'email = " "'), "email"),
        ((), BASE.replace("https://maps", "javascript:maps"), "map_url"),
        ((), BASE.replace('hours = ["Пон: 10-18"]\n', ""), "hours"),
        ((), BASE + "name = ", "невалиден"),
        ((net(), net()), BASE, "mastodon"),
        ((net(key="a/b"),), BASE, "a/b"),
        ((net(key="A"),), BASE, "„A“"),
        ((net(url="javascript:alert(1)"),), BASE, "mastodon"),
        ((net(label=""),), BASE, "label"),
    ],
)
def test_bad_config_names_the_key(toml, nets, text, named):
    path = toml(text, *nets)
    with pytest.raises(ImproperlyConfigured, match=named) as exc:
        site_config.load(path)
    assert "site.toml" in str(exc.value)


def test_missing_file_fails(tmp_path):
    with pytest.raises(ImproperlyConfigured, match="липсва"):
        site_config.load(tmp_path / "nope.toml")


def _settings_value(env, expr):
    full = {"PATH": "", "DJANGO_SECRET_KEY": "x", **env}
    code = f"from config.settings import base; print({expr})"
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=full, capture_output=True, text=True
    )
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_smtp_timeout_default_and_override():
    smtp = {"EMAIL_HOST": "smtp.example.com"}
    expr = 'base.MAILERS["default"]["OPTIONS"]["timeout"]'
    assert _settings_value(smtp, expr) == "10"
    assert _settings_value({**smtp, "EMAIL_TIMEOUT": "3"}, expr) == "3"


def test_media_root_env_var():
    assert _settings_value({"MEDIA_ROOT": ".tmp/x"}, "base.MEDIA_ROOT") == ".tmp/x"
    assert _settings_value({}, "base.MEDIA_ROOT").endswith("/media")
