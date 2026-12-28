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


def scene(seed=0, size=(1200, 800), name="photo.jpg"):
    """A simple landscape-like JPEG (sky gradient, sun, hills) for natural-looking screenshots."""
    from PIL import ImageDraw

    w, h = size
    top = [(90, 150, 220), (240, 150, 110), (60, 80, 140)][seed % 3]
    low = [(200, 230, 250), (250, 220, 150), (150, 150, 210)][seed % 3]
    im = Image.new("RGB", size)
    draw = ImageDraw.Draw(im)
    for y in range(h):  # vertical gradient
        t = y / h
        draw.line(
            [(0, y), (w, y)],
            fill=tuple(int(a + (b - a) * t) for a, b in zip(top, low, strict=True)),
        )
    r = h // 8
    cx, cy = w * (0.25 + 0.2 * (seed % 3)), h * 0.3
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 245, 200))
    for i, shade in enumerate([(70, 110, 80), (40, 80, 60)]):
        base = h * (0.62 + 0.12 * i)
        pts = [(0, h)] + [
            (x, base - h * 0.08 * ((x // (w // 6) + i + seed) % 3)) for x in range(0, w + 1, w // 6)
        ]
        draw.polygon(pts + [(w, h)], fill=shade)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return upload(name, buf.getvalue())
