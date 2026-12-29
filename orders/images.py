import io
import warnings

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import Http404
from PIL import Image, ImageOps, UnidentifiedImageError

# "JPEG" also opens MPO files; "MPO" in this list raises KeyError.
ALLOWED_FORMATS = ["JPEG", "PNG", "WEBP", "HEIF"]

NOT_AN_IMAGE = "Файлът „%(name)s“ не е поддържана снимка. Приемаме JPG, PNG, WebP и HEIC."


def validate_photo(upload):
    """Raise ValidationError (Bulgarian) unless `upload` is an allowed, not too big image."""
    name = upload.name
    max_bytes = settings.UPLOAD_MAX_FILE_MB * 1024 * 1024
    if upload.size > max_bytes:
        raise ValidationError(
            "Файлът „%(name)s“ е твърде голям (най-много %(mb)s MB).",
            params={"name": name, "mb": settings.UPLOAD_MAX_FILE_MB},
        )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # Pillow only warns between 1x and 2x its limit
            with Image.open(upload, formats=ALLOWED_FORMATS) as im:
                width, height = im.size
                if width * height > settings.UPLOAD_MAX_PIXELS:
                    raise ValidationError(
                        "Снимката „%(name)s“ е с твърде голяма резолюция.", params={"name": name}
                    )
                im.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, SyntaxError, OSError):
        # above 2x the limit Pillow itself raises DecompressionBombError
        raise ValidationError(NOT_AN_IMAGE, params={"name": name}) from None
    finally:
        upload.seek(0)


THUMBNAIL_SIZE = 480


def make_thumbnail(photo):
    """Return the storage name of the photo's thumbnail, making it on first use.

    Upright (EXIF turn applied), RGB JPEG, about 480 px, no metadata (nothing is passed to save).
    """
    name = photo.thumbnail_name
    if default_storage.exists(name):
        return name
    try:
        f = photo.file.open("rb")
    except FileNotFoundError:  # file lost on disk: a 404 page, not a 500
        raise Http404("Файлът липсва.") from None
    with f, Image.open(f) as im:
        im.draft("RGB", (THUMBNAIL_SIZE * 2, THUMBNAIL_SIZE * 2))  # JPEG only: decode small
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((THUMBNAIL_SIZE, THUMBNAIL_SIZE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
    return default_storage.save(name, ContentFile(buf.getvalue()))
