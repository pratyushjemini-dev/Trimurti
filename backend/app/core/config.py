from typing import List, Union
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator
from dotenv import load_dotenv
import os

# Calculate explicit directory paths independent of current working directory:
# backend/app/core/config.py -> core -> app -> backend
BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_ENV_PATH = BACKEND_DIR / ".env"
VENV_ENV_PATH = BACKEND_DIR / ".venv" / ".env"
ROOT_ENV_PATH = BACKEND_DIR.parent / ".env"

# Prioritized explicit loading with python-dotenv
# 1. backend/.env (primary canonical location)
# 2. backend/.venv/.env (in case created inside venv)
# 3. project root .env (fallback)
env_sources = [BACKEND_ENV_PATH, VENV_ENV_PATH, ROOT_ENV_PATH]
loaded_file = None
for env_path in env_sources:
    if env_path.is_file():
        load_dotenv(dotenv_path=env_path, override=True)
        if not loaded_file:
            loaded_file = env_path

def _sanitize_no_proxy() -> None:
    # httpx rejects IPv6 entries (e.g. "::1", "[::1]") in NO_PROXY and
    # crashes client construction. Drop them; hostname/IPv4 entries remain.
    # defensively so a malformed proxy env cannot break every provider call.
    for var in ("NO_PROXY", "no_proxy"):
        raw = os.environ.get(var)
        if not raw:
            continue
        fixed = []
        for entry in raw.split(","):
            e = entry.strip()
            if e.count(":") >= 2:
                continue  # httpx cannot parse IPv6 NO_PROXY entries; drop them
            if e:
                fixed.append(e)
        os.environ[var] = ",".join(fixed)

_sanitize_no_proxy()

class Settings(BaseSettings):
    APP_NAME: str = "NARAD"
    APP_VERSION: str = "3.2.0"
    APP_ENV: str = "development"
    NARAD_ENV: str = "development"
    ENVIRONMENT: str = "LOCAL"  # LOCAL | CLOUD | SELF_HOSTED
    PUBLIC_BASE_URL: str = ""
    LOG_LEVEL: str = "INFO"
    NARAD_RUNTIME_MODE: str = "hybrid"  # local | cloud | hybrid
    DEBUG: bool = True
    PORT: int = 8000
    HOST: str = "127.0.0.1"
    API_PORT: int = 8000
    API_HOST: str = "127.0.0.1"
    OFFLINE_MODE: bool = False
    LOCAL_ONLY_MODE: bool = False
    RUNTIME_OPERATION_MODE: str = "AUTO"  # AUTO | LOCAL_ONLY | OFFLINE | CLOUD_PREFERRED

    @property
    def is_cloud(self) -> bool:
        env = os.getenv("ENVIRONMENT")
        if env:
            return env.strip().upper() == "CLOUD"
        app_env = os.getenv("APP_ENV")
        if app_env:
            return app_env.strip().upper() == "CLOUD"
        return self.ENVIRONMENT.upper() == "CLOUD" or self.APP_ENV.upper() == "CLOUD"

    # Database Configuration (SQLite local, PostgreSQL cloud)
    DATABASE_URL: str = "sqlite:///./narad.db"
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20
    DATABASE_POOL_TIMEOUT: int = 30
    KNOWLEDGE_BASE_DIR: str = str(BACKEND_DIR / "data" / "knowledge_base")

    # CORS
    # Union[..., str] is required: pydantic-settings JSON-decodes List[str] env vars
    # BEFORE field validators run, so a comma-separated value such as
    # CORS_ORIGINS="https://a,https://b" (as set in render.yaml) raised SettingsError
    # at import time and crashed the process. With the str arm, JSON decode failures
    # are tolerated and assemble_cors_origins() below always normalizes to List[str].
    CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:5174", "http://127.0.0.1:5174",
        "http://localhost:4173", "http://127.0.0.1:4173"
    ]

    # Security & Protection for Cloud / Production
    NARAD_API_KEY: str = ""  # If set, enforces single-user Bearer/X-Narad-Key auth
    NARAD_NODE_TOKEN: str = ""  # Dedicated credential for local Mac node bridge
    NARAD_NODE_TIMEOUT_SECONDS: float = 120.0  # Node heartbeat expiration window
    MAX_REQUEST_SIZE_BYTES: int = 15 * 1024 * 1024  # 15 MB limit
    RATE_LIMIT_PER_MINUTE: int = 120
    RATE_LIMIT_ENABLED: bool = True
    # Explicit opt-out of the startup auth guard (local dev only). When False,
    # startup is refused in cloud mode or on a non-loopback bind without
    # NARAD_API_KEY / NARAD_NODE_TOKEN configured.
    ALLOW_INSECURE_NO_AUTH: bool = False

    # AI Provider & Model Router Settings
    GROQ_API_KEY: str = ""
    NVIDIA_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    NARAD_DEFAULT_PROVIDER: str = "groq"
    NARAD_DEFAULT_MODEL: str = "openai/gpt-oss-120b"

    # OpenAI + Anthropic (real providers; empty key = honestly unconfigured)
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_TIMEOUT_SECONDS: float = 60.0
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-sonnet-4-5"
    ANTHROPIC_BASE_URL: str = "https://api.anthropic.com/v1"
    ANTHROPIC_TIMEOUT_SECONDS: float = 60.0
    PROVIDER_TIMEOUT_SECONDS: float = 60.0

    # Subsystem enable flags (disable heavy subsystems on low-resource hosts)
    SUBSYSTEM_VOICE_ENABLED: bool = True
    SUBSYSTEM_VISION_ENABLED: bool = True
    SUBSYSTEM_SCHEDULER_ENABLED: bool = True
    SUBSYSTEM_LOCAL_AI_ENABLED: bool = True

    # OpenAI-Compatible Gateway Mesh
    OPENAI_COMPATIBLE_BASE_URL: str = ""
    OPENAI_COMPATIBLE_API_KEY: str = ""
    OPENAI_COMPATIBLE_MODEL: str = ""
    OPENAI_COMPATIBLE_NAME: str = "OpenAI-Compatible Gateway"

    # Ollama Local Fast Model Settings
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3.5:0.8b"
    OLLAMA_TIMEOUT: float = 30.0
    OLLAMA_ENABLED: bool = True

    # Vāṇī Local TTS Engine Settings (Chatterbox Multilingual)
    TTS_PROVIDER: str = "chatterbox"
    TTS_LOCAL: bool = True
    TTS_DEVICE: str = "auto"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def normalize_database_url(cls, v):
        if isinstance(v, str):
            v_clean = v.strip()
            # Render/Fly.io/Heroku provide postgres:// which SQLAlchemy 1.4+ requires as postgresql://
            if v_clean.startswith("postgres://"):
                return "postgresql://" + v_clean[len("postgres://"):]
            return v_clean
        return v

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v):
        if isinstance(v, str):
            v_clean = v.strip()
            if v_clean.startswith("["):
                import json
                try:
                    parsed = json.loads(v_clean)
                    if isinstance(parsed, list):
                        return [str(i).strip() for i in parsed if str(i).strip()]
                except ValueError:
                    pass
            return [i.strip() for i in v_clean.split(",") if i.strip()]
        return v

    @field_validator("OPENAI_BASE_URL", "ANTHROPIC_BASE_URL", mode="before")
    @classmethod
    def validate_provider_base_url(cls, v, info):
        defaults = {"OPENAI_BASE_URL": "https://api.openai.com/v1",
                    "ANTHROPIC_BASE_URL": "https://api.anthropic.com/v1"}
        if v is None or (isinstance(v, str) and not v.strip()):
            return defaults[info.field_name]
        from urllib.parse import urlparse
        url = str(v).strip().rstrip("/")
        parsed = urlparse(url)
        loopback = parsed.hostname in ("localhost", "127.0.0.1", "::1")
        if parsed.scheme == "https" and parsed.hostname:
            return url
        if parsed.scheme == "http" and loopback:
            return url
        raise ValueError(
            f"{info.field_name} must be an https URL (http allowed only for loopback); got {url!r}")

    @field_validator("CORS_ORIGINS", mode="after")
    @classmethod
    def validate_cors_origins(cls, v):
        cleaned = []
        for origin in v or []:
            o = str(origin).strip()
            # Reject opaque "null" origin and any wildcard pattern: with
            # allow_credentials=True these would defeat the allowlist.
            if not o or o.lower() == "null" or "*" in o:
                continue
            if not (o.startswith("http://") or o.startswith("https://")):
                continue
            cleaned.append(o)
        return cleaned

    model_config = SettingsConfigDict(
        env_file=str(loaded_file) if loaded_file else str(BACKEND_ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
