"""Settings read from the environment (see env.example)."""
from dataclasses import dataclass, field
import os
from pathlib import Path


def _int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("HALLENRADAR_DATA", "data")))
    origin: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_ORIGIN", "http://localhost:8000"))
    model: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_MODEL", "claude-opus-5-5"))
    # Translating project data into the reader's language is simple work: a smaller, cheaper model.
    translate: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_TRANSLATE", "1") == "1")
    translate_model: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_TRANSLATE_MODEL", "claude-haiku-5-5"))
    scheduler: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_SCHEDULER", "1") == "1")
    # How many (country, region) slots the nightly search processes.
    # Weekend: all regions from these angles (projekte, kommunal, architekten), starting Saturday night.
    weekend_modes: tuple = field(default_factory=lambda: tuple(
        m for m in os.environ.get("HALLENRADAR_WEEKEND_MODES", "projekte,kommunal,architekten").split(",") if m.strip()))
    # Extra slots on weekday nights (0 = only the weekend search).
    search_slots_per_night: int = field(default_factory=lambda: _int("HALLENRADAR_SLOTS_PER_NIGHT", 0))
    search_hour: int = field(default_factory=lambda: _int("HALLENRADAR_SEARCH_HOUR", 2))
    # Monday mail with the new projects to everyone with radar access (hour, 0-23; -1 = off).
    digest_hour: int = field(default_factory=lambda: _int("HALLENRADAR_DIGEST_HOUR", 7))
    digest_min_relevance: int = field(default_factory=lambda: _int("HALLENRADAR_DIGEST_MIN_RELEVANCE", 40))
    # New projects the assistant verifies automatically per day (0 = only on request).
    auto_verify_per_day: int = field(default_factory=lambda: _int("HALLENRADAR_AUTO_VERIFY", 5))
    linkedin_client_id: str = field(default_factory=lambda: os.environ.get("LINKEDIN_CLIENT_ID", ""))
    linkedin_client_secret: str = field(default_factory=lambda: os.environ.get("LINKEDIN_CLIENT_SECRET", ""))
    linkedin_api_version: str = field(default_factory=lambda: os.environ.get("LINKEDIN_API_VERSION", "202609"))
    # Server mailbox for system mails only (approval requests and confirmations), e.g. IONOS.
    smtp_host: str = field(default_factory=lambda: os.environ.get("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 465))
    smtp_user: str = field(default_factory=lambda: os.environ.get("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.environ.get("SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: os.environ.get("SMTP_FROM", ""))
    notify_to: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_NOTIFY_TO", ""))
    secure_cookies: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_ORIGIN", "").startswith("https://"))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "hallenradar.sqlite3"

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"
