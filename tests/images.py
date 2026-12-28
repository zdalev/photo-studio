"""Test image factories: every image is generated in code, no real photos."""

import io

import pillow_heif
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

pillow_heif.register_heif_opener()


def make_image(fmt="JPEG", size=(40, 30), **save_kwargs):
    buf = io.BytesIO()
    Image.new("RGB", size, "orange").save(buf, fmt, **save_kwargs)
    return buf.getvalue()


def upload(name, data, content_type="application/octet-stream"):
    return SimpleUploadedFile(name, data, content_type=content_type)


def jpeg(name="a.jpg"):
    return upload(name, make_image("JPEG"))


def mpo(name="mpo.jpg"):
    extra = [Image.new("RGB", (40, 30))]
    return upload(name, make_image("MPO", save_all=True, append_images=extra))


def png(name="b.png"):
    return upload(name, make_image("PNG"))


def webp(name="c.webp"):
    return upload(name, make_image("WEBP"))


def heic(name="d.heic"):
    return upload(name, make_image("HEIF", quality=80))


def fake_jpg(name="notes.jpg"):
    return upload(name, b"this is plain text, not an image")


def gif(name="e.gif"):
    return upload(name, make_image("GIF"))


def light_png(size, name="big.png"):
    """Mode '1' PNG: many pixels, a tiny file."""
    buf = io.BytesIO()
    Image.new("1", size).save(buf, "PNG")
    return upload(name, buf.getvalue())
