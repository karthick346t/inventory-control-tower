from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
    )

    app_name: str = Field(min_length=1)
    app_version: str = Field(min_length=1)
    app_env: str = Field(min_length=1)
    dev_user_id: str = ""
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


settings = Settings()
