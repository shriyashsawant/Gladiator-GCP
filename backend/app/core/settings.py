"""Every setting, read from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_env: Literal["local", "staging", "prod"] = "prod"
    jwt_secret: str = ""
    agent_password: str = ""  # an empty password means nobody can sign in as that user
    officer_password: str = ""
    admin_password: str = ""
    sqlite_path: str = "db/edm.db"  # both are rebuilt from other data, so never committed
    chroma_path: str = "db/chroma"
    records_path: str = "../dataset/records/orders.jsonl"
    data_dir: str = "../dataset"  # holds rag/ and rules/; used when there is no bucket
    static_dir: str = "static"
    gcp_project_id: str = ""  # empty: local run with the free embedding model
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_location: str = "global"
    embedding_model: str = "text-embedding-005"
    embedding_location: str = "us-central1"
    gemini_api_key: str = ""  # optional free-tier fallback; synthetic data only
    bucket: str = ""  # empty: files are kept in files_dir
    files_dir: str = "/tmp/edm-files"
    events_audience: str = ""  # URL Eventarc calls
    events_service_account: str = ""
    behind_gateway: bool = False  # true only when the backend is private, behind app/gateway.py


@lru_cache
def get_settings() -> Settings:
    return Settings()
