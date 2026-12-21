from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import quote

import httpx

from app.ocr.image import prepare_image
from app.ocr.models import (
    gemini_api_key,
    gemini_model,
    llm_base_url,
    llm_key,
    llm_model,
    openai_api_key,
    openai_model,
    vision_api_key,
)

RECEIPT_PROMPT = """이 이미지는 한국 영수증 또는 카드매출전표입니다.
보이는 값만 JSON으로 추출하세요. 설명, 마크다운, 따옴표 바깥 글자는 넣지 마세요.
보이지 않거나 확신이 없으면 해당 값은 null로 두세요. 0으로 추정하지 마세요.
카드번호, 카드 소유자, 가맹점번호는 절대 넣지 마세요.

반환 형식:
{
  "doc": "미확인 | 카드매출전표 | 현금영수증 | 세금계산서/계산서 | 카드사 이용확인서 | 거래명세표 | 주문내역 | 간이영수증 | 해외 영수증 | 기타",
  "tax": "unknown | taxable | exempt | mixed | foreign",
  "aiNote": "손글씨 비고가 있으면 그대로, 없으면 빈 문자열",
  "biz": "사업자등록번호. 예: 123-45-67890",
  "merchant": "상호 또는 가맹점명",
  "date": "결제일자 YYYY-MM-DD",
  "approval": "카드 승인번호 또는 현금영수증 승인번호",
  "total": 총 결제금액 숫자,
  "supply": 과세 물품 공급가액 숫자,
  "exempt": 면세 물품가액 숫자,
  "vat": 부가세 숫자
}
"""

OCR_TIMEOUT = httpx.Timeout(90.0, connect=20.0)


class OcrProviderError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


def _error_message(response: httpx.Response) -> str:
    raw = response.text
    try:
        payload = response.json()
    except json.JSONDecodeError:
        return raw[:400] or f"요청이 실패했습니다. ({response.status_code})"
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, str) and error:
            return error
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if payload.get("message"):
            return str(payload["message"])
    return raw[:400] or f"요청이 실패했습니다. ({response.status_code})"


def _gemini_text(payload: Any) -> str:
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    parts = (((candidates or [{}])[0] or {}).get("content") or {}).get("parts") or []
    texts = [part.get("text", "") for part in parts if isinstance(part, dict) and part.get("text") and not part.get("thought")]
    return "".join(texts).strip()


def _openai_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    from_output = "".join(
        part.get("text", "")
        for item in payload.get("output") or []
        if isinstance(item, dict)
        for part in item.get("content") or []
        if isinstance(part, dict) and part.get("type") == "output_text" and part.get("text")
    ).strip()
    if from_output:
        return from_output

    choices = payload.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    content = (choices[0].get("message") or {}).get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        ).strip()
    return ""


async def _post_json(url: str, *, headers: dict[str, str], body: dict[str, Any]) -> httpx.Response:
    async with httpx.AsyncClient(timeout=OCR_TIMEOUT) as client:
        return await client.post(url, headers=headers, json=body)


async def run_gemini(data: bytes, content_type: str, prompt: str = RECEIPT_PROMPT) -> str:
    api_key = gemini_api_key()
    if not api_key:
        raise OcrProviderError("Gemini API 키가 없습니다.")
    image, mime = prepare_image(data, content_type)
    model = gemini_model()
    response = await _post_json(
        f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent",
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        body={
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inlineData": {"mimeType": mime, "data": base64.b64encode(image).decode("ascii")}},
                    ],
                }
            ],
            "generationConfig": {"responseMimeType": "application/json"},
        },
    )
    if not response.is_success:
        raise OcrProviderError(_error_message(response))
    return _gemini_text(response.json())


async def run_openai(
    data: bytes,
    content_type: str,
    filename: str,
    prompt: str = RECEIPT_PROMPT,
) -> str:
    api_key = openai_api_key()
    if not api_key:
        raise OcrProviderError("OpenAI API 키가 없습니다.")
    image, mime = prepare_image(data, content_type)
    data_url = f"data:{mime};base64,{base64.b64encode(image).decode('ascii')}"
    model = openai_model()
    response = await _post_json(
        "https://api.openai.com/v1/responses",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        body={
            "model": model,
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": prompt},
                        {"type": "input_image", "image_url": data_url, "detail": "original"},
                    ],
                }
            ],
        },
    )
    if response.is_success:
        return _openai_text(response.json())
    if response.status_code != 404:
        raise OcrProviderError(_error_message(response))

    chat = await _post_json(
        "https://api.openai.com/v1/chat/completions",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        body={
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}},
                    ],
                }
            ],
        },
    )
    if not chat.is_success:
        raise OcrProviderError(_error_message(chat))
    return _openai_text(chat.json())


async def run_llm_prompt(
    model_id: str,
    data: bytes,
    content_type: str,
    filename: str,
    prompt: str,
) -> str:
    if model_id == "gemini-4-carbon":
        return await run_gemini(data, content_type, prompt)
    if model_id == "gpt-6.2-sol":
        return await run_openai(data, content_type, filename, prompt)
    if model_id == "qwen-3.5-27b":
        return await run_internal_llm(data, content_type, prompt)
    raise OcrProviderError("영수증 위치를 찾을 수 있는 LLM이 없습니다.")


async def run_internal_llm(
    data: bytes,
    content_type: str,
    prompt: str = RECEIPT_PROMPT,
) -> str:
    api_key = llm_key()
    if not api_key:
        raise OcrProviderError("사내 LLM 키가 없습니다.")
    image, mime = prepare_image(data, content_type)
    try:
        response = await _post_json(
            f"{llm_base_url()}/chat/completions",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            body={
                "model": llm_model(),
                "reasoning_effort": "none",
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{mime};base64,{base64.b64encode(image).decode('ascii')}"},
                            },
                        ],
                    }
                ],
            },
        )
    except httpx.RequestError as exc:
        raise OcrProviderError(
            "사내 LLM 서버에 연결하지 못했습니다. enscape24 Wi-Fi에 연결되어 있는지 확인해 주세요."
        ) from exc
    if not response.is_success:
        raise OcrProviderError(_error_message(response))
    return _openai_text(response.json())


async def run_vision(data: bytes, content_type: str) -> str:
    api_key = vision_api_key()
    if not api_key:
        raise OcrProviderError("Google Cloud Vision API 키가 없습니다.")
    image, _mime = prepare_image(data, content_type)
    response = await _post_json(
        f"https://vision.googleapis.com/v1/images:annotate?key={quote(api_key, safe='')}",
        headers={"Content-Type": "application/json"},
        body={
            "requests": [
                {
                    "image": {"content": base64.b64encode(image).decode("ascii")},
                    "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
                }
            ]
        },
    )
    if not response.is_success:
        raise OcrProviderError(_error_message(response))
    payload = response.json()
    first = ((payload.get("responses") or [{}])[0]) if isinstance(payload, dict) else {}
    error = first.get("error") if isinstance(first, dict) else None
    if isinstance(error, dict) and error.get("message"):
        raise OcrProviderError(str(error["message"]))
    text = ((first.get("fullTextAnnotation") or {}).get("text") or "").strip()
    if text:
        return text
    annotations = first.get("textAnnotations") or []
    if annotations and isinstance(annotations[0], dict):
        return str(annotations[0].get("description") or "").strip()
    return ""
