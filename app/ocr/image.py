from io import BytesIO

from PIL import Image, ImageOps

MAX_LONG_SIDE = 1600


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
