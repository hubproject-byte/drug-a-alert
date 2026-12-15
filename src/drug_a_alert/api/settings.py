"""API runtime settings, read from environment variables (12-factor style).

The same image runs locally, in Docker and in the cloud; only the environment
changes. Defaults work for local development with no configuration.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from drug_a_alert import config


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    model_path: Path = field(
        default_factory=lambda: Path(os.getenv("MODEL_PATH", config.MODELS_DIR / "alert_model.joblib"))
    )
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", config.INTERIM_DIR)))
    model_history_path: Path = field(
        default_factory=lambda: Path(os.getenv("MODEL_HISTORY_PATH", config.MODELS_DIR / "history.jsonl"))
    )
    actions_db: Path = field(
        default_factory=lambda: Path(os.getenv("ACTIONS_DB", config.PROJECT_ROOT / "data" / "app" / "actions.db"))
    )
    cors_origins: list[str] = field(
        default_factory=lambda: _list(os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"))
    )
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    max_batch_size: int = field(default_factory=lambda: int(os.getenv("MAX_BATCH_SIZE", "1000")))


def get_settings() -> Settings:
    return Settings()
