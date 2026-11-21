"""Background jobs.

- every 2 hours: Google Alerts
- Friday night: learn rules from the team's decisions (see search/learning.py)
- every night (search hour): procurement portals, contact suggestions, automatic checks and
  follow-ups by the assistant, optionally a few extra search slots
- weekend (from Saturday, search hour): web search over all regions from every configured angle;
  progress is stored, so a restart continues where it stopped
- Monday (digest hour): mail with the new projects to everyone with radar access
"""
import asyncio
from datetime import datetime, timedelta
import logging

from . import digest, notify
from .assistant import pipeline
from .ai import AIError
from .search import alerts, engine, learning, portals

log = logging.getLogger(__name__)
ALERT_INTERVAL = 2 * 3600


def weekend_start(at: datetime, hour: int) -> datetime | None:
    """Start of the current weekend search window (Saturday at `hour`), or None outside it."""
    saturday = (at - timedelta(days=(at.weekday() - 5) % 7)).replace(hour=hour, minute=0, second=0, microsecond=0)
    if at.weekday() in (5, 6) and at >= saturday:
        return saturday
    return None


class Scheduler:
    def __init__(self, state):
        self.state = state
        self._lock = asyncio.Lock()
        self._last_alerts = 0.0
        self._last_night = ""
        self._last_digest = ""

    def start(self):
        self._tasks = [asyncio.create_task(self._loop()), asyncio.create_task(self._publish_loop())]

    async def stop(self):
        for task in getattr(self, "_tasks", []):
            task.cancel()

    async def _loop(self):
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("scheduler tick failed")
            await asyncio.sleep(600)

    async def _publish_loop(self):
        # Scheduled LinkedIn posts and system mails are checked every minute, independent of long search runs.
        while True:
            try:
                if getattr(self.state, "publish_due", None):
                    await asyncio.to_thread(self.state.publish_due)
            except Exception:
                log.exception("LinkedIn publishing tick failed")
            await asyncio.sleep(60)

    async def tick(self, at: datetime | None = None):
        clock = (lambda: at) if at else datetime.now  # tests pass a fixed time
        at = clock()
        db, ai, settings = self.state.db, self.state.ai, self.state.settings
        if self._lock.locked():
            return  # a long weekend search is still running
        async with self._lock:
            if at.weekday() == 0 and settings.digest_hour >= 0 and at.hour >= settings.digest_hour \
                    and self._last_digest != at.date().isoformat() and not self._digest_done(at):
                self._last_digest = at.date().isoformat()
                if await asyncio.to_thread(digest.send, db, ai, settings):
                    await asyncio.to_thread(notify.deliver, db, settings)
            if not ai.configured():
                return
            if at.timestamp() - self._last_alerts >= ALERT_INTERVAL:
                self._last_alerts = at.timestamp()
                await asyncio.to_thread(alerts.run, db, ai)
            night = at.date().isoformat()
            if at.hour == settings.search_hour and self._last_night != night:
                self._last_night = night
                await asyncio.to_thread(portals.run, db, ai)
                if settings.search_slots_per_night and weekend_start(at, settings.search_hour) is None:
                    for slot in engine.next_slots(db, settings.search_slots_per_night, modes=list(settings.weekend_modes)):
                        await asyncio.to_thread(engine.run_slot, db, ai, slot["country"], slot["region"], slot["mode"])
                if at.weekday() == 4 and learning.due(db):  # Friday night: learn before the weekend search
                    try:
                        await asyncio.to_thread(learning.run, db, ai)
                    except (AIError, ValueError) as e:
                        log.warning("learning failed: %s", e)
                for project_id in pipeline.contact_candidates(db, settings.contacts_per_night):
                    await self._safe(pipeline.find_contacts, project_id)
                for project_id in pipeline.auto_verify_candidates(db, settings.auto_verify_per_day):
                    await self._safe(pipeline.verify_and_plan, project_id)
                for project_id in pipeline.due_followups(db):
                    await self._safe(pipeline.follow_up, project_id)
            start = weekend_start(at, settings.search_hour)
            if start is not None:
                await self._weekend(start, clock)

    async def _weekend(self, start: datetime, clock):
        """Work through every slot not searched since the weekend started; stops on Monday."""
        db, ai, settings = self.state.db, self.state.ai, self.state.settings
        done = set()
        while weekend_start(clock(), settings.search_hour) is not None:
            batch = engine.next_slots(db, 1, modes=list(settings.weekend_modes), before=int(start.timestamp()))
            if not batch:
                return
            slot = batch[0]
            key = (slot["country"], slot["region"], slot["mode"])
            if key in done:  # never loop on a slot that could not be marked
                return
            done.add(key)
            result = await asyncio.to_thread(engine.run_slot, db, ai, slot["country"], slot["region"], slot["mode"])
            if result["error"]:
                log.warning("weekend search %s: %s", result["label"], result["error"])
                if "Limit" in result["error"] or "Schlüssel" in result["error"]:
                    return  # out of credit or key problem: try again at the next tick
                engine.mark_done(db, slot)  # skip a broken slot instead of retrying it all weekend

    def _digest_done(self, at: datetime) -> bool:
        row = self.state.db.one("SELECT value FROM settings WHERE key='digest:sent'")
        return bool(row) and datetime.fromtimestamp(int(row["value"])).date() == at.date()

    async def _safe(self, fn, project_id):
        try:
            await asyncio.to_thread(fn, self.state.db, self.state.ai, project_id)
        except AIError as e:
            log.warning("assistant job for project %s failed: %s", project_id, e)
