from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_env: Literal["local", "staging", "prod"] = "prod"
    jwt_secret: str = ""
    demo_password: str = ""
    sqlite_path: str = "/tmp/edm.db"
    records_path: str = "../dataset/synthetic_world_fixtures.jsonl"
    static_dir: str = "static"
    storage_bucket: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
