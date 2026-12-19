from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "enscape-backend"
    APP_ENV: Literal["local", "dev", "prod"] = "local"
    DEBUG: bool = False

    POSTGRES_HOST: str
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_DB: str

    # .env에는 쉼표로 구분해서 적는다: CORS_ORIGINS=http://localhost:3000,http://localhost:5173
    CORS_ORIGINS: Annotated[list[str], NoDecode] = []
    CORS_ALLOW_CREDENTIALS: bool = True

    JWT_SECRET: str = "yeongsujjak-local-dev-secret"
    JWT_EXPIRES_SECONDS: int = 60 * 60 * 24 * 7
    AUTH_COOKIE_NAME: str = "yeongsujjak_token"
    WEB_AUTH_COOKIE_NAME: str = "yeongsujjak_web_token"
    WEB_ADMIN_EMPLOYEE_ID: str = "9001"
    WEB_DEMO_PASSWORD: str = "1234"
    WEB_ADMIN_KEY: str = "2470"

    UPLOAD_DIR: Path = PROJECT_ROOT / "uploads"
    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024

    GEMINI_API_KEY: str = ""
    GOOGLE_GENERATIVE_AI_API_KEY: str = ""
    GOOGLE_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    GOOGLE_CLOUD_VISION_API_KEY: str = ""
    GOOGLE_VISION_API_KEY: str = ""
    GOOGLE_CLOUD_API_KEY: str = ""
    LLM_KEY: str = ""
    LLM_BASE_URL: str = "http://192.168.51.238/llm/v1"
    LLM_MODEL: str = "qwen3.5:27b"
    GEMINI_4_CARBON_MODEL: str = "gemini-4-carbon"
    GEMINI_MODEL: str = ""
    OPENAI_MODEL: str = "gpt-6.2-sol"
    OCR_DEFAULT_MODEL: str = ""

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def split_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def require_prod_secret(self) -> "Settings":
        if self.APP_ENV == "prod" and self.JWT_SECRET == "yeongsujjak-local-dev-secret":
            raise ValueError("운영 환경에서는 JWT_SECRET을 별도 값으로 설정해야 합니다.")
        return self

    @property
    def database_url(self) -> URL:
        # URL.create는 비밀번호의 특수문자를 안전하게 이스케이프한다.
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_HOST,
            port=self.POSTGRES_PORT,
            database=self.POSTGRES_DB,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
