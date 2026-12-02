import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    mode: str
    database_url: str
    command_timeout: float
    cluster_id: str | None
    log_files: tuple[str, ...]


def get_settings() -> Settings:
    mode = os.getenv("QUEUELENS_MODE", "DEMO").upper()
    if mode not in {"DEMO", "LIVE_OPENPBS"}:
        raise ValueError("QUEUELENS_MODE must be DEMO or LIVE_OPENPBS")
    default_db = Path(__file__).resolve().parents[1] / "queuelens.db"
    log_files = tuple(path.strip() for path in os.getenv("QUEUELENS_LOG_FILES", "").split(",") if path.strip())
    return Settings(
        mode=mode,
        database_url=os.getenv("QUEUELENS_DATABASE_URL", f"sqlite:///{default_db}"),
        command_timeout=float(os.getenv("QUEUELENS_COMMAND_TIMEOUT", "10")),
        cluster_id=os.getenv("QUEUELENS_CLUSTER_ID"),
        log_files=log_files,
    )


settings = get_settings()
