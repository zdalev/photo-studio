import pytest

from tests.e2e.conftest import SHOTS, shot

pytestmark = pytest.mark.e2e


def test_home_mobile(page, live_server):
    page.goto(live_server.url + "/")
    assert page.get_attribute("html", "lang") == "bg"
    shot(page, "09-home-mobile")
    assert (SHOTS / "09-home-mobile.png").stat().st_size > 0
