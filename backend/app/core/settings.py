from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_env: Literal["local", "staging", "prod"] = "prod"
    jwt_secret: str = ""
    demo_password: str = ""
    sqlite_path: str = "/tmp/edm.db"
    static_dir: str = "static"


@lru_cache
def get_settings() -> Settings:
    return Settings()
