"""Background prediction jobs. Events are kept so a late WebSocket subscriber sees the whole run."""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import AsyncIterator, Awaitable, Callable

logger = logging.getLogger(__name__)

MAX_FINISHED_JOBS = 50
Emit = Callable[[dict], Awaitable[None]]
Runner = Callable[[Emit], Awaitable[int]]  # returns the stored prediction id


@dataclass
class Job:
    id: str
    key: str
    status: str = "queued"          # queued | running | done | error
    prediction_id: int | None = None
    error: str | None = None
    events: list[dict] = field(default_factory=list)
    created_utc: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    changed: asyncio.Condition = field(default_factory=asyncio.Condition)

    @property
    def finished(self) -> bool:
        return self.status in ("done", "error")

    def to_dict(self) -> dict:
        return {"job_id": self.id, "game": self.key, "status": self.status,
                "prediction_id": self.prediction_id, "error": self.error}

    async def emit(self, event: dict) -> None:
        async with self.changed:
            self.events.append({"seq": len(self.events)} | event)
            self.changed.notify_all()

    async def stream(self) -> AsyncIterator[dict]:
        sent = 0
        while True:
            async with self.changed:
                await self.changed.wait_for(lambda: len(self.events) > sent or self.finished)
                batch, done = self.events[sent:], self.finished
            for event in batch:
                yield event
            sent += len(batch)
            if done:
                return


class JobManager:
    """Runs one prediction at a time: LLM free tiers allow few concurrent calls."""

    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()

    def active(self) -> list[Job]:
        return [j for j in self.jobs.values() if not j.finished]

    def unstored_on(self, utc_day: str) -> int:
        """Jobs that spent (or will spend) LLM calls that day without a stored prediction yet."""
        return sum(j.status != "done" and j.created_utc.startswith(utc_day) for j in self.jobs.values())

    def find_active(self, key: str) -> Job | None:
        return next((j for j in self.active() if j.key == key), None)

    def submit(self, key: str, runner: Runner) -> Job:
        job = Job(id=uuid.uuid4().hex, key=key)
        self.jobs[job.id] = job
        task = asyncio.create_task(self._run(job, runner))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        finished = [j.id for j in self.jobs.values() if j.finished]
        for old in finished[:max(0, len(finished) - MAX_FINISHED_JOBS)]:
            del self.jobs[old]
        return job

    async def _run(self, job: Job, runner: Runner) -> None:
        async with self._lock:
            job.status = "running"
            await job.emit({"type": "job_started", "game": job.key})
            try:
                prediction_id = await runner(job.emit)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("prediction job %s failed", job.key)
                await self._finish(job, "error", {"type": "error", "message": str(exc)}, error=str(exc))
            else:
                await self._finish(job, "done", {"type": "saved", "prediction_id": prediction_id},
                                   prediction_id=prediction_id)

    @staticmethod
    async def _finish(job: Job, status: str, event: dict, **attrs) -> None:
        # Last event and final status change together, so a stream never ends without the event.
        async with job.changed:
            job.events.append({"seq": len(job.events)} | event)
            job.status = status
            for k, v in attrs.items():
                setattr(job, k, v)
            job.changed.notify_all()

    async def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
