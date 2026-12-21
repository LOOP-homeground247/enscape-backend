import base64
from pathlib import Path

from app.core.errors import ApiError
from app.ocr.detect import detect_receipt_boxes
from app.ocr.image import crop_receipt
from app.ocr.models import default_model, is_model_id, model_configured
from app.ocr.parse import parse_model_output
from app.ocr.providers import (
    OcrProviderError,
    run_gemini,
    run_internal_llm,
    run_openai,
    run_vision,
)
from app.schemas.receipts import RecognitionBatch, RecognitionImage, RecognitionItem, RecognitionResult


def resolve_model(model: str | None) -> str:
    requested = (model or "").strip()
    if requested:
        if not is_model_id(requested):
            raise ApiError(400, "VALIDATION_ERROR", "지원하지 않는 OCR 모델입니다.")
        if not model_configured(requested):
            raise ApiError(503, "OCR_UNAVAILABLE", "선택한 OCR 모델을 사용할 수 없습니다.")
        return requested
    chosen = default_model()
    if not chosen:
        raise ApiError(503, "OCR_UNAVAILABLE", "사용할 수 있는 OCR 모델이 없습니다.")
    return chosen


async def read_receipt(
    data: bytes,
    content_type: str,
    filename: str,
    model: str,
) -> RecognitionResult:
    if model == "gemini-4-carbon":
        text = await run_gemini(data, content_type)
        return parse_model_output(text, structured=True)
    if model == "gpt-6.2-sol":
        text = await run_openai(data, content_type, filename)
        return parse_model_output(text, structured=True)
    if model == "qwen-3.5-27b":
        text = await run_internal_llm(data, content_type)
        return parse_model_output(text, structured=True)
    text = await run_vision(data, content_type)
    return parse_model_output(text, structured=False)


def to_item(result: RecognitionResult, image: RecognitionImage | None = None) -> RecognitionItem:
    return RecognitionItem(
        doc=result.doc,
        tax=result.tax,
        aiNote=result.aiNote,
        values=result.values,
        states=result.states,
        image=image,
    )


async def recognize_receipt_image(
    data: bytes,
    content_type: str,
    filename: str,
    model: str | None,
) -> RecognitionBatch:
    chosen = resolve_model(model)
    try:
        boxes = await detect_receipt_boxes(data, content_type, filename, chosen)
        if len(boxes) <= 1:
            return RecognitionBatch(items=[to_item(await read_receipt(data, content_type, filename, chosen))])

        stem = Path(filename or "receipt").stem or "receipt"
        items: list[RecognitionItem] = []
        for index, box in enumerate(boxes, start=1):
            cropped = crop_receipt(data, box)
            if not cropped:
                continue
            result = await read_receipt(cropped, "image/jpeg", f"{stem}-{index}.jpg", chosen)
            items.append(
                to_item(
                    result,
                    RecognitionImage(
                        mimeType="image/jpeg",
                        name=f"{stem}-{index}.jpg",
                        base64=base64.b64encode(cropped).decode("ascii"),
                    ),
                )
            )
        if len(items) <= 1:
            return RecognitionBatch(items=[to_item(await read_receipt(data, content_type, filename, chosen))])
        return RecognitionBatch(items=items)
    except OcrProviderError as exc:
        raise ApiError(503, "OCR_UNAVAILABLE", exc.message) from exc
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(503, "OCR_UNAVAILABLE", "영수증을 읽지 못했습니다.") from exc
