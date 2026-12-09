"""Settings read from the environment (see env.example)."""
from dataclasses import dataclass, field
import os
from pathlib import Path


ALL_MODES = ("sport", "wohnungsbau", "gewerblich", "architekten")


def _modes(value: str) -> tuple:
    """Angles for the monthly search; old names (projekte, kommunal) from before the segment split mean all."""
    chosen = [m.strip() for m in value.split(",") if m.strip()]
    if not chosen or {"projekte", "kommunal"} & set(chosen):
        return ALL_MODES
    return tuple(m for m in chosen if m in ALL_MODES) or ALL_MODES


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
    # Opening a project without contacts starts the contact search right away
    auto_contacts: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_AUTO_CONTACTS", "1") == "1")
    # New alerts are sorted into segment and topic by Claude right away
    auto_sort: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_AUTO_SORT", "1") == "1")
    translate_model: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_TRANSLATE_MODEL", "claude-haiku-5-5"))
    # Judging alert and portal hits (many short texts, no web search): the small model is ~40x cheaper per token
    judge_model: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_JUDGE_MODEL", "claude-haiku-5-5"))
    # Stock review of existing projects against the Junckers scope (no web search, so a small model is enough)
    review_model: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_REVIEW_MODEL", "claude-haiku-5-5"))
    # Contact search: the research step (web search) runs on a mid-size model; reading the office website and
    # checking addresses is done by JSCAN itself, sorting the result by the small judge model.
    contact_model: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_CONTACT_MODEL", "claude-sonnet-5-5"))
    # Add the ready-made alerts of new regions (Saudi Arabia, Nigeria) once
    seed_alerts: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_SEED_ALERTS", "1") == "1")
    scheduler: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_SCHEDULER", "1") == "1")
    # How many (country, region) slots the nightly search processes.
    # Weekend: all regions from these angles (sport, wohnungsbau, gewerblich, architekten), from Saturday night.
    # Web search over all regions. Default: only by hand (Quellen → "Komplette Suche starten").
    # HALLENRADAR_SEARCH_DAY=1 would run it automatically once a month from the 1st (search hour).
    sweep_modes: tuple = field(default_factory=lambda: _modes(
        os.environ.get("HALLENRADAR_SEARCH_MODES", "") or os.environ.get("HALLENRADAR_WEEKEND_MODES", "")))
    search_day: int = field(default_factory=lambda: min(28, max(0, _int("HALLENRADAR_SEARCH_DAY", 0))))  # 0 = off
    # Extra slots on other nights (0 = only the monthly search).
    search_slots_per_night: int = field(default_factory=lambda: _int("HALLENRADAR_SLOTS_PER_NIGHT", 0))
    # Evening run (alerts, portals, contact suggestions) so new projects are there in the morning
    search_hour: int = field(default_factory=lambda: _int("HALLENRADAR_SEARCH_HOUR", 20))
    timezone: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_TIMEZONE", "Europe/Berlin"))
    # Morning mail whenever there are new projects (1), or only Mondays (0)
    digest_daily: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_DIGEST_DAILY", "1") == "1")
    # Monday mail with the new projects to everyone with radar access (hour, 0-23; -1 = off).
    digest_hour: int = field(default_factory=lambda: _int("HALLENRADAR_DIGEST_HOUR", 7))
    digest_min_relevance: int = field(default_factory=lambda: _int("HALLENRADAR_DIGEST_MIN_RELEVANCE", 40))
    # New projects the assistant verifies automatically per day (0 = only on request).
    # Automatic assistant checks per night (web research, the most expensive job) – 0 = only on demand
    auto_verify_per_day: int = field(default_factory=lambda: _int("HALLENRADAR_AUTO_VERIFY", 0))
    # Projects per night that get a contact suggestion before anyone opens them (opening one searches right away)
    contacts_per_night: int = field(default_factory=lambda: _int("HALLENRADAR_CONTACTS_PER_NIGHT", 5))
    linkedin_client_id: str = field(default_factory=lambda: os.environ.get("LINKEDIN_CLIENT_ID", ""))
    linkedin_client_secret: str = field(default_factory=lambda: os.environ.get("LINKEDIN_CLIENT_SECRET", ""))
    linkedin_api_version: str = field(default_factory=lambda: os.environ.get("LINKEDIN_API_VERSION", "202609"))
    # Server mailbox for system mails only (approval requests and confirmations), e.g. IONOS.
    smtp_host: str = field(default_factory=lambda: os.environ.get("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 465))
    smtp_user: str = field(default_factory=lambda: os.environ.get("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.environ.get("SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: os.environ.get("SMTP_FROM", ""))
    # Court Buddy mailbox: system mails of the COURT-MEMBER area (notices about requests, customers'
    # password links) come from here; without it they use the main mailbox above.
    court_smtp_host: str = field(default_factory=lambda: os.environ.get("COURT_SMTP_HOST", "") or os.environ.get("SMTP_HOST", ""))
    court_smtp_port: int = field(default_factory=lambda: _int("COURT_SMTP_PORT", 465))
    court_smtp_user: str = field(default_factory=lambda: os.environ.get("COURT_SMTP_USER", ""))
    court_smtp_password: str = field(default_factory=lambda: os.environ.get("COURT_SMTP_PASSWORD", ""))
    court_smtp_from: str = field(default_factory=lambda: os.environ.get("COURT_SMTP_FROM", "") or os.environ.get("COURT_SMTP_USER", ""))
    notify_to: str = field(default_factory=lambda: os.environ.get("HALLENRADAR_NOTIFY_TO", ""))
    secure_cookies: bool = field(default_factory=lambda: os.environ.get("HALLENRADAR_ORIGIN", "").startswith("https://"))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "hallenradar.sqlite3"

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"
