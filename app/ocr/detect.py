from __future__ import annotations

from typing import Any

from app.ocr.image import ReceiptBox
from app.ocr.models import default_model, model_configured
from app.ocr.parse import extract_json_value
from app.ocr.providers import OcrProviderError, run_llm_prompt

DETECT_PROMPT = """이 사진에서 영수증, 카드매출전표, 현금영수증, 세금계산서처럼 따로 떨어진 증빙을 모두 찾으세요.
설명, 마크다운, 따옴표 바깥 글자는 넣지 마세요.
각 영수증의 위치는 사진 전체 너비와 높이를 1로 본 비율입니다.
rotation은 글자가 바로 보이도록 시계 방향으로 돌려야 하는 각도이며 0, 90, 180, 270 중 하나입니다.
영수증이 한 장뿐이면 항목을 하나만 넣으세요. 찾지 못하면 빈 배열을 넣으세요.

반환 형식:
{
  "receipts": [
    {
      "x": 0.0,
      "y": 0.0,
      "width": 1.0,
      "height": 1.0,
      "rotation": 0
    }
  ]
}
"""

LLM_MODELS = ("gemini-4-carbon", "gpt-6.2-sol", "qwen-3.5-27b")
MIN_BOX_RATIO = 0.04
IOU_MERGE = 0.55


def detect_model(selected: str) -> str | None:
    if selected in LLM_MODELS and model_configured(selected):
        return selected
    for model_id in LLM_MODELS:
        if model_configured(model_id):
            return model_id
    fallback = default_model()
    if fallback in LLM_MODELS:
        return fallback
    return None


def _as_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def _normalize_ratio(value: float, scale: float) -> float:
    if scale <= 0:
        return 0.0
    return max(0.0, min(1.0, value / scale))


def _scale_for(values: list[float]) -> float:
    peak = max(values) if values else 1.0
    if peak <= 1.5:
        return 1.0
    if peak <= 100.0:
        return 100.0
    if peak <= 1000.0:
        return 1000.0
    return peak


def _rotation(value: Any) -> int:
    number = _as_float(value)
    if number is None:
        return 0
    snapped = int(round(number / 90.0) * 90) % 360
    return snapped if snapped in {0, 90, 180, 270} else 0


def _box_from_item(item: Any) -> ReceiptBox | None:
    if not isinstance(item, dict):
        return None

    raw_values: list[float] = []
    for key in ("x", "y", "width", "height", "xmin", "ymin", "xmax", "ymax", "left", "top", "right", "bottom"):
        number = _as_float(item.get(key))
        if number is not None:
            raw_values.append(number)
    box_list = item.get("box") or item.get("bbox") or item.get("box_2d")
    if isinstance(box_list, list):
        raw_values.extend(number for number in (_as_float(value) for value in box_list) if number is not None)
    scale = _scale_for(raw_values)

    x = _as_float(item.get("x") if item.get("x") is not None else item.get("left"))
    y = _as_float(item.get("y") if item.get("y") is not None else item.get("top"))
    width = _as_float(item.get("width"))
    height = _as_float(item.get("height"))
    xmin = _as_float(item.get("xmin"))
    ymin = _as_float(item.get("ymin"))
    xmax = _as_float(item.get("xmax") if item.get("xmax") is not None else item.get("right"))
    ymax = _as_float(item.get("ymax") if item.get("ymax") is not None else item.get("bottom"))

    if isinstance(box_list, list) and len(box_list) >= 4:
        first, second, third, fourth = (_as_float(value) for value in box_list[:4])
        if None not in {first, second, third, fourth}:
            # Gemini box_2d uses [ymin, xmin, ymax, xmax].
            if item.get("box_2d") is not None:
                ymin, xmin, ymax, xmax = first, second, third, fourth
            else:
                xmin, ymin, xmax, ymax = first, second, third, fourth

    if None not in {xmin, ymin, xmax, ymax}:
        x = xmin
        y = ymin
        width = xmax - xmin
        height = ymax - ymin

    if None in {x, y, width, height}:
        return None

    nx = _normalize_ratio(x, scale)
    ny = _normalize_ratio(y, scale)
    nw = _normalize_ratio(width, scale)
    nh = _normalize_ratio(height, scale)
    if nw < MIN_BOX_RATIO or nh < MIN_BOX_RATIO:
        return None
    if nx + nw > 1:
        nw = max(0.0, 1 - nx)
    if ny + nh > 1:
        nh = max(0.0, 1 - ny)
    if nw < MIN_BOX_RATIO or nh < MIN_BOX_RATIO:
        return None
    return ReceiptBox(x=nx, y=ny, width=nw, height=nh, rotation=_rotation(item.get("rotation")))


def _iou(a: ReceiptBox, b: ReceiptBox) -> float:
    left = max(a.x, b.x)
    top = max(a.y, b.y)
    right = min(a.x + a.width, b.x + b.width)
    bottom = min(a.y + a.height, b.y + b.height)
    overlap = max(0.0, right - left) * max(0.0, bottom - top)
    union = a.width * a.height + b.width * b.height - overlap
    return overlap / union if union else 0.0


def _dedupe(boxes: list[ReceiptBox]) -> list[ReceiptBox]:
    kept: list[ReceiptBox] = []
    for box in sorted(boxes, key=lambda item: item.width * item.height, reverse=True):
        if any(_iou(box, other) >= IOU_MERGE for other in kept):
            continue
        kept.append(box)
    return sorted(kept, key=lambda item: (round(item.y, 2), round(item.x, 2)))


def parse_receipt_boxes(text: str) -> list[ReceiptBox]:
    payload = extract_json_value(text)
    items: list[Any]
    if isinstance(payload, dict):
        raw = payload.get("receipts") or payload.get("items") or payload.get("boxes") or []
        items = raw if isinstance(raw, list) else []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []
    boxes = [box for box in (_box_from_item(item) for item in items) if box]
    return _dedupe(boxes)


async def detect_receipt_boxes(
    data: bytes,
    content_type: str,
    filename: str,
    selected_model: str,
) -> list[ReceiptBox]:
    model_id = detect_model(selected_model)
    if not model_id:
        return []
    try:
        text = await run_llm_prompt(model_id, data, content_type, filename, DETECT_PROMPT)
    except OcrProviderError:
        return []
    return parse_receipt_boxes(text)
