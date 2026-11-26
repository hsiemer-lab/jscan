"""Background jobs (times in HALLENRADAR_TIMEZONE, default Europe/Berlin).

- every evening (search hour, default 20:00): alerts, procurement portals, contact suggestions,
  due follow-ups by the assistant (and automatic checks if switched on); Fridays also learning
  (see search/learning.py) – so new projects are in the system the next morning
- web search over all regions: by hand only (default); with HALLENRADAR_SEARCH_DAY once a month from
  that day, progress stored so a restart continues where it stopped
- every morning (digest hour, default 7:00): mail with the new projects of each person's regions,
  only when there are new ones; Mondays also with their own follow-ups
"""
import asyncio
from datetime import datetime, timedelta
import logging
from zoneinfo import ZoneInfo

from . import digest, notify
from .assistant import pipeline
from .ai import AIError
from .search import alerts, engine, learning, portals

log = logging.getLogger(__name__)


SWEEP_DAYS = 6  # the monthly search may take several nights (credit limits, restarts); it stops after this


def sweep_start(at: datetime, hour: int, day: int = 1) -> datetime | None:
    """Start of this month's search window (`day` at `hour`), or None outside it; day 0 = automatic search off."""
    if day <= 0:
        return None
    start = at.replace(day=day, hour=hour, minute=0, second=0, microsecond=0)
    if start <= at < start + timedelta(days=SWEEP_DAYS):
        return start
    return None


class Scheduler:
    def __init__(self, state):
        self.state = state
        self._lock = asyncio.Lock()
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
        zone = ZoneInfo(self.state.settings.timezone)
        clock = (lambda: at) if at else (lambda: datetime.now(zone).replace(tzinfo=None))  # tests pass a fixed time
        at = clock()
        db, ai, settings = self.state.db, self.state.ai, self.state.settings
        if self._lock.locked():
            return  # the long monthly search is still running
        async with self._lock:
            monday = at.weekday() == 0
            if (settings.digest_daily or monday) and settings.digest_hour >= 0 and at.hour >= settings.digest_hour \
                    and self._last_digest != at.date().isoformat() and not self._digest_done(at):
                self._last_digest = at.date().isoformat()
                # new projects every morning; a mail with only follow-ups (no new projects) only on Mondays
                if await asyncio.to_thread(digest.send, db, ai, settings, None, None, monday):
                    await asyncio.to_thread(notify.deliver, db, settings)
            if not ai.configured():
                return
            night = at.date().isoformat()
            if at.hour == settings.search_hour and self._last_night != night:
                self._last_night = night
                await asyncio.to_thread(alerts.run, db, ai)
                await asyncio.to_thread(portals.run, db, ai)
                if settings.search_slots_per_night and sweep_start(at, settings.search_hour, settings.search_day) is None:
                    for slot in engine.next_slots(db, settings.search_slots_per_night, modes=list(settings.sweep_modes)):
                        await asyncio.to_thread(engine.run_slot, db, ai, slot["country"], slot["region"], slot["mode"])
                # Friday night, and right before the monthly search: learn from the team's decisions
                if (at.weekday() == 4 or (settings.search_day and at.day == settings.search_day)) and learning.due(db):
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
            start = sweep_start(at, settings.search_hour, settings.search_day)
            if start is not None:
                await self._sweep(start, clock)

    async def _sweep(self, start: datetime, clock):
        """Work through every slot not searched since this month's search started."""
        db, ai, settings = self.state.db, self.state.ai, self.state.settings
        done = set()
        while sweep_start(clock(), settings.search_hour, settings.search_day) is not None:
            batch = engine.next_slots(db, 1, modes=list(settings.sweep_modes), before=int(start.timestamp()))
            if not batch:
                return
            slot = batch[0]
            key = (slot["country"], slot["region"], slot["mode"])
            if key in done:  # never loop on a slot that could not be marked
                return
            done.add(key)
            result = await asyncio.to_thread(engine.run_slot, db, ai, slot["country"], slot["region"], slot["mode"])
            if result["error"]:
                log.warning("monthly search %s: %s", result["label"], result["error"])
                if "Limit" in result["error"] or "Schlüssel" in result["error"]:
                    return  # out of credit or key problem: try again at the next tick
                engine.mark_done(db, slot)  # skip a broken slot instead of retrying it all month

    def _digest_done(self, at: datetime) -> bool:
        row = self.state.db.one("SELECT value FROM settings WHERE key='digest:sent'")
        return bool(row) and datetime.fromtimestamp(int(row["value"])).date() == at.date()

    async def _safe(self, fn, project_id):
        try:
            await asyncio.to_thread(fn, self.state.db, self.state.ai, project_id)
        except AIError as e:
            log.warning("assistant job for project %s failed: %s", project_id, e)
