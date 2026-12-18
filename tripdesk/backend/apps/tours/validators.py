"""Upload checks for destination photos.

We open the file with Pillow instead of trusting the extension or the
browser's content type, so a renamed .exe or a broken file is rejected.
"""
import uuid
from pathlib import Path

from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible

MAX_BYTES = 5 * 1024 * 1024
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MIN_WIDTH, MIN_HEIGHT = 800, 450


def validate_destination_photo(f):
    if f.size > MAX_BYTES:
        raise ValidationError(f"Photo is {f.size / 1024 / 1024:.1f} MB; the limit is 5 MB.")
    from PIL import Image, UnidentifiedImageError

    try:
        f.seek(0)
        with Image.open(f) as img:
            fmt, (w, h) = img.format, img.size
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ValidationError("This file isn't a valid image. Upload a JPEG, PNG or WebP photo.")
    finally:
        f.seek(0)
    if fmt not in ALLOWED_FORMATS:
        raise ValidationError(f"{fmt} images aren't supported. Upload a JPEG, PNG or WebP photo.")
    if w < MIN_WIDTH or h < MIN_HEIGHT:
        raise ValidationError(f"Photo is {w}×{h}px; it needs to be at least {MIN_WIDTH}×{MIN_HEIGHT}px to look sharp.")


@deconstructible
class RandomFilename:
    """Store uploads under a random name: no clashes, no user-controlled paths."""

    def __init__(self, folder):
        self.folder = folder

    def __call__(self, instance, filename):
        ext = Path(filename).suffix.lower()[:5] or ".jpg"
        return f"{self.folder}/{uuid.uuid4().hex}{ext}"
