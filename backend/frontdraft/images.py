from dataclasses import dataclass
from io import BytesIO

from fastapi import HTTPException, Request
from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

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


async def read_upload(request: Request) -> CheckedImage:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "The image exceeds the 8 MB upload limit")
        data.extend(chunk)
    try:
        image = await run_in_threadpool(check_image, bytes(data))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    media_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    if media_type != image.media_type:
        raise HTTPException(415, "Send the image with its matching PNG, JPEG, or WebP content type")
    return image
