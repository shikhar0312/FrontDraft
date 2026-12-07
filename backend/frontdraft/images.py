from dataclasses import dataclass
from io import BytesIO

from PIL import Image, UnidentifiedImageError

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 20_000_000
FORMATS = {"PNG": (".png", "image/png"), "JPEG": (".jpg", "image/jpeg"), "WEBP": (".webp", "image/webp")}


@dataclass(frozen=True)
class CheckedImage:
    data: bytes
    extension: str
    media_type: str
    width: int
    height: int


def check_image(data: bytes) -> CheckedImage:
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Choose a PNG, JPEG, or WebP up to 8 MB")
    try:
        with Image.open(BytesIO(data), formats=list(FORMATS)) as image:
            width, height = image.size
            if width * height > MAX_PIXELS or getattr(image, "is_animated", False):
                raise ValueError("Use a still image with at most 20 million pixels")
            extension, media_type = FORMATS[image.format]
            image.verify()
        with Image.open(BytesIO(data), formats=list(FORMATS)) as image:
            image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as error:
        raise ValueError("The file is not a readable PNG, JPEG, or WebP image") from error
    return CheckedImage(data, extension, media_type, width, height)
