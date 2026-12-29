import re
import tomllib
from functools import cache

from django.core.exceptions import ImproperlyConfigured

REQUIRED = ("name", "phone", "email", "address", "map_url")
KEY_RE = re.compile(r"[a-z0-9-]+")


def _bad(path, what):
    return ImproperlyConfigured(f"site.toml ({path}): {what}")


def _check_url(path, name, value):
    if not isinstance(value, str) or not value.startswith(("https://", "http://")):
        raise _bad(path, f"„{name}“ трябва да е връзка, започваща с https:// или http://")


@cache
def load(path):
    """Read and check site.toml once per path. Raises ImproperlyConfigured (Bulgarian)."""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        raise _bad(path, "файлът липсва") from None
    except tomllib.TOMLDecodeError as exc:
        raise _bad(path, f"невалиден файл ({exc})") from None
    for key in REQUIRED:
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise _bad(path, f"липсва или е празно „{key}“")
    hours = data.get("hours")
    if not isinstance(hours, list) or not hours or not all(isinstance(h, str) for h in hours):
        raise _bad(path, "„hours“ трябва да е непразен списък от редове")
    _check_url(path, "map_url", data["map_url"])
    seen = set()
    for i, net in enumerate(data.get("social", [])):
        for key in ("key", "label", "url"):
            if not isinstance(net.get(key), str) or not net[key].strip():
                raise _bad(path, f"липсва или е празно „social[{i}].{key}“")
        key = net["key"]
        if not KEY_RE.fullmatch(key):
            raise _bad(path, f"„social.key“ „{key}“: само малки латински букви, цифри и тире")
        if key in seen:
            raise _bad(path, f"„social.key“ „{key}“ се повтаря")
        seen.add(key)
        _check_url(path, f"social.url ({key})", net["url"])
    data.setdefault("social", [])
    return data
