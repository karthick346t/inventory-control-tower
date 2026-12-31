from pathlib import Path
from typing import Literal, Self

from pydantic import Field, HttpUrl, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
        extra="ignore",
    )

    app_name: str = Field(min_length=1)
    app_version: str = Field(min_length=1)
    app_env: str = Field(min_length=1)
    jwt_secret: SecretStr = Field(default=SecretStr(""), repr=False)
    jwt_issuer: str = Field(default="ict-api", min_length=1)
    jwt_audience: str = Field(default="ict-web", min_length=1)
    access_minutes: int = Field(default=30, ge=1, le=30)
    session_hours: int = Field(default=8, ge=1, le=8)
    cookie_secure: bool = False
    login_attempts: int = Field(default=10, ge=1, le=1000)
    login_window_seconds: int = Field(default=60, ge=1, le=3600)
    debug: bool = False
    api_prefix: str = Field(pattern=r"^(/[a-zA-Z0-9_-]+)+$")

    platform_db_host: str = Field(min_length=1)
    platform_db_port: int = Field(ge=1, le=65535)
    platform_db_name: str = Field(min_length=1)
    platform_db_user: str = Field(min_length=1)
    platform_db_password: SecretStr = Field(default=SecretStr(""), repr=False)

    ict_db_host: str = Field(min_length=1)
    ict_db_port: int = Field(ge=1, le=65535)
    ict_db_name: str = Field(min_length=1)
    ict_db_user: str = Field(min_length=1)
    ict_db_password: SecretStr = Field(default=SecretStr(""), repr=False)

    ai_enabled: bool = False
    ai_provider: Literal["groq", "azure"] = "groq"
    ai_model: str = Field(default="openai/gpt-oss-20b", min_length=1)
    ai_timeout_seconds: float = Field(default=20, gt=0, allow_inf_nan=False)
    ai_max_output_tokens: int = Field(default=1024, gt=0)
    groq_api_key: SecretStr = Field(default=SecretStr(""), repr=False)
    azure_openai_endpoint: str = ""
    azure_openai_deployment: str = ""
    azure_openai_api_version: str = ""
    azure_openai_api_key: SecretStr = Field(default=SecretStr(""), repr=False)

    @model_validator(mode="after")
    def validate_ai_provider(self) -> Self:
        if not self.ai_enabled:
            return self
        if self.ai_provider == "groq":
            if not self.groq_api_key.get_secret_value().strip():
                raise ValueError("Groq requires GROQ_API_KEY")
            return self

        endpoint = HttpUrl(self.azure_openai_endpoint)
        if endpoint.scheme != "https" or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
            raise ValueError("Use an HTTPS Azure endpoint without credentials, query or fragment")
        if not (self.azure_openai_deployment and self.azure_openai_api_version
                and self.azure_openai_api_key.get_secret_value().strip()):
            raise ValueError("Azure OpenAI requires an HTTPS endpoint, deployment, API version and key")
        return self


settings = Settings()
