"""Claude access: web research with sources, then schema-bound extraction.

Research and extraction are separate requests on purpose: structured outputs
cannot be combined with citations, and keeping the list of pages the research
actually retrieved lets callers reject any URL the extraction step invents.
"""
from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit, urlunsplit

import anthropic
from pydantic import BaseModel

from .db import Database, now

log = logging.getLogger(__name__)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
T = TypeVar("T", bound=BaseModel)


class AIError(Exception):
    pass


def normalize_url(url: str) -> str:
    """Comparable form of a URL: scheme/host lower-cased, no fragment, no trailing slash."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname.lower().removeprefix("www.")
    return urlunsplit(("https", host, parts.path.rstrip("/"), parts.query, ""))


@dataclass
class Research:
    text: str
    sources: dict[str, str] = field(default_factory=dict)  # normalized url -> title
    urls: dict[str, str] = field(default_factory=dict)     # normalized url -> original url

    def add(self, url: str, title: str = ""):
        key = normalize_url(url)
        if key:
            self.urls.setdefault(key, url)
            if title or key not in self.sources:
                self.sources[key] = title or self.sources.get(key, "")

    def verified(self, urls: list[str]) -> list[str]:
        """Original URLs among `urls` that the research really retrieved."""
        return [self.urls[k] for k in (normalize_url(u) for u in urls) if k in self.urls]


class AI:
    judge_model: str | None = None  # small model for high-volume judging (set from the settings)
    contact_model: str | None = None  # web research for contacts (set from the settings)

    def __init__(self, db: Database, model: str, key_file: Path, client: anthropic.Anthropic | None = None):
        self.db = db
        self.model = model
        self.key_file = key_file
        self._client = client

    # --- key management -------------------------------------------------
    def configured(self) -> bool:
        return self._client is not None or bool(self._key())

    def _key(self) -> str:
        try:
            stored = self.key_file.read_text().strip()
        except OSError:
            stored = ""
        return stored or os.environ.get("ANTHROPIC_API_KEY", "").strip()

    def save_key(self, key: str):
        key = key.strip()
        if not key.startswith("sk-ant-"):
            raise AIError("Das sieht nicht nach einem Anthropic-API-Schlüssel aus (beginnt mit sk-ant-).")
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        self.key_file.touch(mode=0o600, exist_ok=True)
        self.key_file.write_text(key)
        self._client = None

    @property
    def client(self) -> anthropic.Anthropic:
        if self._client is None:
            key = self._key()
            if not key:
                raise AIError("Es ist noch kein Anthropic-API-Schlüssel hinterlegt.")
            self._client = anthropic.Anthropic(api_key=key, max_retries=3)
        return self._client

    # --- bookkeeping ----------------------------------------------------
    def _record(self, purpose: str, response):
        usage = response.usage
        tools = getattr(usage, "server_tool_use", None)
        with self.db.tx() as conn:
            conn.execute(
                "INSERT INTO usage (ts, purpose, model, input_tokens, output_tokens, cache_read_tokens, web_searches) "
                "VALUES (?,?,?,?,?,?,?)",
                (now(), purpose, getattr(response, "model", self.model), usage.input_tokens or 0,
                 usage.output_tokens or 0, getattr(usage, "cache_read_input_tokens", 0) or 0,
                 getattr(tools, "web_search_requests", 0) or 0 if tools else 0))

    @staticmethod
    def _check(response):
        if response.stop_reason == "refusal":
            raise AIError("Claude hat diese Anfrage abgelehnt.")

    def _call(self, fn, model: str | None = None, **kwargs):
        try:
            if model and model != self.model:  # smaller models (translation) have no server-side fallback
                return fn(model=model, **kwargs)
            return fn(model=self.model, betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        except anthropic.AuthenticationError as e:
            raise AIError("Der Anthropic-API-Schlüssel wurde abgelehnt.") from e
        except anthropic.PermissionDeniedError as e:
            raise AIError("Der API-Schlüssel hat keine Berechtigung für dieses Modell.") from e
        except anthropic.RateLimitError as e:
            raise AIError("Anthropic meldet ein Limit (Rate-Limit oder Guthaben). Später erneut versuchen.") from e
        except anthropic.BadRequestError as e:
            raise AIError(f"Anfrage abgelehnt: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Anthropic-Fehler {e.status_code}. Später erneut versuchen.") from e
        except anthropic.APIConnectionError as e:
            raise AIError("Keine Verbindung zur Anthropic-API.") from e

    # --- public API -----------------------------------------------------
    def research(self, purpose: str, system: str, prompt: str, *, max_searches: int = 8,
                 max_fetches: int = 4, effort: str = "medium", model: str | None = None) -> Research:
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches}]
        if max_fetches:
            tools.append({"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": max_fetches})
        messages = [{"role": "user", "content": prompt}]
        result = Research(text="")
        texts = []
        for _ in range(5):  # initial turn plus up to four pause_turn continuations
            response = self._call(
                self.client.beta.messages.create, model=model, max_tokens=16000, system=system, messages=messages,
                tools=tools, output_config={"effort": effort})
            self._record(purpose, response)
            self._check(response)
            for block in response.content:
                kind = block.type
                if kind == "web_search_tool_result" and isinstance(block.content, list):
                    for item in block.content:
                        result.add(item.url, item.title)
                elif kind == "web_fetch_tool_result" and getattr(block.content, "type", "") == "web_fetch_result":
                    result.add(block.content.url, getattr(block.content.content, "title", "") or "")
                elif kind == "text":
                    texts.append(block.text)
                    for citation in block.citations or []:
                        if getattr(citation, "url", None):
                            result.add(citation.url, getattr(citation, "title", "") or "")
            if response.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": response.content})
        result.text = "\n".join(texts).strip()
        if not result.text:
            raise AIError("Die Recherche hat keinen Text geliefert.")
        return result

    def write(self, purpose: str, system: str, content: str, *, effort: str = "medium", max_tokens: int = 8000) -> str:
        """Plain text generation without tools."""
        response = self._call(
            self.client.beta.messages.create, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": content}], output_config={"effort": effort})
        self._record(purpose, response)
        self._check(response)
        text = "\n".join(b.text for b in response.content if b.type == "text").strip()
        if not text or response.stop_reason == "max_tokens":
            raise AIError("Die Antwort war leer oder unvollständig.")
        return text

    def extract(self, purpose: str, system: str, content: str, schema: type[T], *, effort: str = "low",
                model: str | None = None) -> T:
        response = self._call(
            self.client.beta.messages.parse, model=model, max_tokens=16000, system=system,
            messages=[{"role": "user", "content": content}], output_format=schema,
            output_config={"effort": effort})
        self._record(purpose, response)
        self._check(response)
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise AIError("Die strukturierte Antwort war unvollständig.")
        return response.parsed_output


def sources_block(research: Research) -> str:
    lines = [f"- {research.urls[k]} | {title}" for k, title in research.sources.items()]
    return "Abgerufene Quellen (nur diese URLs verwenden):\n" + "\n".join(lines)
