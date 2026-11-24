import hashlib
import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_MIME = {"jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
EXTENSIONS = {"jpeg": "jpg", "png": "png", "webp": "webp"}
MAX_EDGE = 1024


class ImageRejected(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class PreparedImage:
    image: Image.Image
    sha256: str
    format_name: str
    mime: str
    width: int
    height: int
    clean_bytes: bytes

    @property
    def extension(self) -> str:
        return EXTENSIONS[self.format_name]


def sniff_format(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def prepare_image(data: bytes, *, max_bytes: int, max_megapixels: int) -> PreparedImage:
    if not data:
        raise ImageRejected("empty_file", "The uploaded file is empty")
    if len(data) > max_bytes:
        raise ImageRejected("too_large", f"Image exceeds {max_bytes // (1024 * 1024)} MB")
    format_name = sniff_format(data)
    if format_name is None:
        raise ImageRejected("unsupported_media", "Only JPEG, PNG and WebP images are accepted")
    max_pixels = max_megapixels * 1_000_000
    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                probe = Image.open(io.BytesIO(data))
                probe.verify()
                image = Image.open(io.BytesIO(data))
                if (image.format or "").lower() != format_name:
                    raise ImageRejected("mime_mismatch", "File signature does not match decoded format")
                if getattr(image, "is_animated", False) or getattr(image, "n_frames", 1) > 1:
                    raise ImageRejected("animated", "Animated images are not supported")
                width, height = image.size
                if width * height > max_pixels:
                    raise ImageRejected("too_many_pixels", f"Image exceeds {max_megapixels} megapixels")
                image.load()
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
                raise ImageRejected("too_many_pixels", f"Image exceeds {max_megapixels} megapixels") from error
            except (UnidentifiedImageError, OSError, SyntaxError) as error:
                raise ImageRejected("corrupt_image", "The image could not be decoded") from error
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit
    oriented = ImageOps.exif_transpose(image)
    rgb = oriented.convert("RGB")
    rgb.thumbnail((MAX_EDGE, MAX_EDGE))
    buffer = io.BytesIO()
    rgb.save(buffer, format="JPEG", quality=90)
    return PreparedImage(
        image=rgb,
        sha256=hashlib.sha256(data).hexdigest(),
        format_name=format_name,
        mime=ALLOWED_MIME[format_name],
        width=width,
        height=height,
        clean_bytes=buffer.getvalue(),
    )
