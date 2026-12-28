import io

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image

from orders.images import make_thumbnail
from orders.models import Order, Photo
from tests import images


def make_photo(data, name="p.jpg"):
    order = Order.objects.create(name="A", email="a@example.com", phone="123456")
    return Photo.objects.create(
        order=order, file=ContentFile(data, name=name), original_name=name, size=len(data)
    )


def thumb(photo):
    with default_storage.open(make_thumbnail(photo)) as f:
        return Image.open(io.BytesIO(f.read()))


@pytest.mark.django_db
def test_thumbnail_is_upright_small_and_without_exif():
    src = Image.new("RGB", (1200, 800), "orange")
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 clockwise when shown -> portrait
    exif[0x010F] = "Fake Camera"
    gps = exif.get_ifd(0x8825)
    gps[1] = "N"  # fake GPS tag
    buf = io.BytesIO()
    src.save(buf, "JPEG", exif=exif)
    photo = make_photo(buf.getvalue())
    t = thumb(photo)
    assert t.format == "JPEG" and t.size[0] < t.size[1] and max(t.size) <= 480
    assert len(t.getexif()) == 0 and "exif" not in t.info
    assert default_storage.exists(photo.thumbnail_name)


@pytest.mark.django_db
@pytest.mark.parametrize("fmt", ["PNG", "WEBP", "HEIF"])
def test_thumbnail_other_formats(fmt):
    t = thumb(make_photo(images.make_image(fmt, size=(900, 600)), name=f"p.{fmt.lower()}"))
    assert t.format == "JPEG" and t.size == (480, 320)


@pytest.mark.django_db
def test_thumbnail_is_cached():
    photo = make_photo(images.make_image("JPEG", size=(600, 400)))
    first = make_thumbnail(photo)
    mtime = default_storage.get_modified_time(first)
    assert make_thumbnail(photo) == first
    assert default_storage.get_modified_time(first) == mtime
