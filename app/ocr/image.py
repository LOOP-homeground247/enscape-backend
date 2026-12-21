from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageOps

MAX_LONG_SIDE = 1600
CROP_PADDING = 0.03
MIN_CROP_SIDE = 24


@dataclass(frozen=True)
class ReceiptBox:
    x: float
    y: float
    width: float
    height: float
    rotation: int = 0


def prepare_image(data: bytes, content_type: str) -> tuple[bytes, str]:
    """Resize large receipt photos so LLM requests stay small."""
    try:
        image = Image.open(BytesIO(data))
        image = ImageOps.exif_transpose(image)
        image.load()
    except Exception:
        mime = content_type if content_type.startswith("image/") else "image/jpeg"
        return data, mime

    long_side = max(image.width, image.height)
    scale = MAX_LONG_SIDE / long_side if long_side > MAX_LONG_SIDE else 1
    output_mime = "image/jpeg" if content_type in {"image/jpeg", "image/jpg"} else "image/png"
    if scale == 1 and content_type in {"image/jpeg", "image/jpg", "image/png"}:
        return data, "image/jpeg" if content_type == "image/jpg" else content_type

    width = max(1, round(image.width * scale))
    height = max(1, round(image.height * scale))
    if scale != 1:
        image = image.resize((width, height), Image.Resampling.LANCZOS)

    if output_mime == "image/jpeg":
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        elif image.mode == "L":
            image = image.convert("RGB")
    elif image.mode not in {"RGB", "RGBA", "L"}:
        image = image.convert("RGBA")

    buffer = BytesIO()
    if output_mime == "image/jpeg":
        image.save(buffer, format="JPEG", quality=88)
    else:
        image.save(buffer, format="PNG")
    return buffer.getvalue(), output_mime


def open_prepared_image(data: bytes) -> Image.Image | None:
    try:
        image = Image.open(BytesIO(data))
        image = ImageOps.exif_transpose(image)
        image.load()
        if image.mode not in {"RGB", "L"}:
            image = image.convert("RGB")
        elif image.mode == "L":
            image = image.convert("RGB")
        return image
    except Exception:
        return None


def crop_receipt(data: bytes, box: ReceiptBox) -> bytes | None:
    image = open_prepared_image(data)
    if image is None:
        return None

    pad_x = box.width * CROP_PADDING
    pad_y = box.height * CROP_PADDING
    left = max(0, int(round((box.x - pad_x) * image.width)))
    top = max(0, int(round((box.y - pad_y) * image.height)))
    right = min(image.width, int(round((box.x + box.width + pad_x) * image.width)))
    bottom = min(image.height, int(round((box.y + box.height + pad_y) * image.height)))
    if right - left < MIN_CROP_SIDE or bottom - top < MIN_CROP_SIDE:
        return None

    cropped = image.crop((left, top, right, bottom))
    rotation = box.rotation % 360
    if rotation:
        cropped = cropped.rotate(-rotation, expand=True)

    long_side = max(cropped.width, cropped.height)
    if long_side > MAX_LONG_SIDE:
        scale = MAX_LONG_SIDE / long_side
        cropped = cropped.resize(
            (max(1, round(cropped.width * scale)), max(1, round(cropped.height * scale))),
            Image.Resampling.LANCZOS,
        )

    buffer = BytesIO()
    cropped.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()
