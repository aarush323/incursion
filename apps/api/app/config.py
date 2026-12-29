from pathlib import Path
from hashlib import sha256
import base64
import os
from sqlalchemy import URL as DatabaseURL

from cryptography.fernet import Fernet
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]
PRIVATE = ROOT / ".local"
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PRIVATE / "app.env", extra="ignore")
    field_db_password: str
    field_secret: str
    field_origin: str = "http://127.0.0.1:3000"
    collection_mode: str = "fixture"
    field_db_host: str = "127.0.0.1"
    field_port: int = 55438
    field_db_user: str = "fieldapp"
    field_db_name: str | None = None
    field_db_sslmode: str = "prefer"
    field_key_storage: str = "file"
    openrouter_api_key: str = ""
    openrouter_model: str = "deepseek/deepseek-v4-flash-0731"

settings = Settings()
if settings.collection_mode not in {"fixture", "live"}:
    raise ValueError("Unsupported COLLECTION_MODE")
if settings.field_key_storage not in {"file", "db"}:
    raise ValueError("Unsupported FIELD_KEY_STORAGE")
DEMO = settings.collection_mode == "fixture"
DATABASE = settings.field_db_name or ("fieldmark" if DEMO else "fieldmark_live")
URL = DatabaseURL.create("postgresql+psycopg", username=settings.field_db_user,
    password=settings.field_db_password, host=settings.field_db_host,
    port=settings.field_port, database=DATABASE,
    query={"sslmode": settings.field_db_sslmode})
ISSUER = "fieldmark-demo" if DEMO else "fieldmark"
os.environ.setdefault("FIELD_MARK_KEY_FILE",str(PRIVATE / (ISSUER+".pem")))
cipher = Fernet(base64.urlsafe_b64encode(sha256((ISSUER+settings.field_secret).encode()).digest()))
