from typing import Literal

from app.core.config import settings

ModelId = Literal[
    "gemini-4-carbon",
    "gpt-6.2-sol",
    "qwen-3.5-27b",
    "google-cloud-vision",
]

MODEL_IDS: tuple[ModelId, ...] = (
    "gemini-4-carbon",
    "gpt-6.2-sol",
    "qwen-3.5-27b",
    "google-cloud-vision",
)

MODELS = [
    {
        "id": "gemini-4-carbon",
        "name": "Gemini 4 Carbon",
        "provider": "Google",
        "description": "영수증 사진에서 항목을 읽습니다.",
    },
    {
        "id": "gpt-6.2-sol",
        "name": "GPT-6.2 Sol",
        "provider": "OpenAI",
        "description": "영수증 사진에서 항목을 읽습니다.",
    },
    {
        "id": "qwen-3.5-27b",
        "name": "Qwen 3.5 27B",
        "provider": "사내 LLM",
        "description": "사내 LLM으로 영수증 항목을 읽습니다. enscape24 Wi-Fi에서만 됩니다.",
    },
    {
        "id": "google-cloud-vision",
        "name": "Google Cloud Vision OCR",
        "provider": "Google Cloud",
        "description": "영수증 글자를 읽은 뒤 항목으로 나눕니다.",
    },
]


def first_env(*values: str) -> str:
    for value in values:
        if value and value.strip():
            return value.strip()
    return ""


def gemini_api_key() -> str:
    return first_env(
        settings.GEMINI_API_KEY,
        settings.GOOGLE_GENERATIVE_AI_API_KEY,
        settings.GOOGLE_API_KEY,
    )


def openai_api_key() -> str:
    return first_env(settings.OPENAI_API_KEY)


def vision_api_key() -> str:
    return first_env(
        settings.GOOGLE_CLOUD_VISION_API_KEY,
        settings.GOOGLE_VISION_API_KEY,
        settings.GOOGLE_CLOUD_API_KEY,
        settings.GOOGLE_API_KEY,
    )


def llm_key() -> str:
    return first_env(settings.LLM_KEY)


def gemini_model() -> str:
    return first_env(settings.GEMINI_4_CARBON_MODEL, settings.GEMINI_MODEL) or "gemini-4-carbon"


def openai_model() -> str:
    return first_env(settings.OPENAI_MODEL) or "gpt-6.2-sol"


def llm_model() -> str:
    return first_env(settings.LLM_MODEL) or "qwen3.5:27b"


def llm_base_url() -> str:
    return (first_env(settings.LLM_BASE_URL) or "http://192.168.51.238/llm/v1").rstrip("/")


def is_model_id(value: str) -> bool:
    return value in MODEL_IDS


def model_configured(model_id: str) -> bool:
    if model_id == "gemini-4-carbon":
        return bool(gemini_api_key())
    if model_id == "gpt-6.2-sol":
        return bool(openai_api_key())
    if model_id == "qwen-3.5-27b":
        return bool(llm_key())
    if model_id == "google-cloud-vision":
        return bool(vision_api_key())
    return False


def list_models() -> list[dict]:
    return [{**model, "configured": model_configured(model["id"])} for model in MODELS]


def default_model() -> str | None:
    preferred = settings.OCR_DEFAULT_MODEL.strip()
    if preferred and is_model_id(preferred) and model_configured(preferred):
        return preferred
    for model_id in MODEL_IDS:
        if model_configured(model_id):
            return model_id
    return None
