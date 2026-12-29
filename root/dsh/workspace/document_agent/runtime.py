"""Shared inference admission and a bounded dependency scheduler."""
from __future__ import annotations

import asyncio
import datetime
import time
from collections import deque
from dataclasses import dataclass, field

from .model import CapacityError, InvalidOutput, ModelError


class WorkerPool:
    def __init__(self, context):
        self.context = context
        self.config = context.settings
        self.limit = self.config.max_inflight_tokens or self.config.effective_context
        self.condition = asyncio.Condition()
        self.used = self.active = 0
        self.queue = deque()

    async def call(self, messages, *, exclusive=False, submitted=None, profile=None):
        queued = time.monotonic()
        async with asyncio.timeout(self.config.request_timeout):
            tokens = await self.context.backend.count(messages)
        tokenized = time.monotonic()
        reservation = tokens + self.config.output_tokens + self.config.safety_tokens
        if reservation > min(self.context.effective, self.limit):
            raise CapacityError("serialized request exceeds effective context")
        ticket = object()
        async with self.condition:
            self.queue.append(ticket)
            try:
                await self.condition.wait_for(lambda: (
                    self.queue[0] is ticket and
                    self.active < self.config.max_concurrent_workers and
                    self.used + reservation <= self.limit and
                    (not exclusive or not self.active)))
                self.active += 1
                self.used += self.limit if exclusive else reservation
            finally:
                self.queue.remove(ticket)
                self.condition.notify_all()
        try:
            waited = time.monotonic() - tokenized
            if submitted:
                submitted()
            async with asyncio.timeout(self.config.request_timeout):
                if profile and hasattr(self.context.backend, "complete_as"):
                    response = await self.context.backend.complete_as(
                        profile, messages, self.config.output_tokens)
                else:
                    response = await self.context.backend.complete(messages, self.config.output_tokens)
            actual = response.usage.get("prompt_tokens")
            output = response.usage.get("completion_tokens")
            if actual != tokens or type(output) is not int or not 0 <= output <= self.config.output_tokens:
                raise InvalidOutput("backend usage does not match token preflight and output cap")
            return response.value, {"queue_seconds": round(waited, 4),
                                    "tokenize_seconds": round(tokenized - queued, 4),
                                    "request_seconds": round(response.seconds, 4),
                                    "ttft_seconds": response.ttft,
                                    "after_first_token_seconds": response.seconds - response.ttft if response.ttft is not None else None,
                                    "prompt_tokens": tokens, "completion_tokens": output}
        finally:
            async with self.condition:
                self.active -= 1
                self.used -= self.limit if exclusive else reservation
                self.condition.notify_all()


@dataclass
class Job:
    job_id: str
    execute: object
    metadata: dict = field(default_factory=dict)
    dependencies: tuple[str, ...] = ()


@dataclass
class Outcome:
    state: str
    value: object = None
    error: str | None = None


class Scheduler:
    """Dependencies are waited on outside the shared inference pool."""

    def __init__(self, store, settings):
        self.store = store
        self.config = settings

    async def run(self, task_id, jobs, *, completed=None):
        done = dict(completed or {})
        pending = {job.job_id: job for job in jobs}
        if len(pending) != len(jobs) or pending.keys() & done.keys():
            raise ValueError("duplicate DAG job ID")
        if any(set(job.dependencies) - (pending.keys() | done.keys()) for job in jobs):
            raise ValueError("unknown DAG dependency")
        running = {}
        for job in jobs:
            self.store.job(task_id, job.job_id, "pending", 0, self.describe(job))

        def propagate_failures():
            for key, job in list(pending.items()):
                if any(dep in done and done[dep].state != "succeeded" for dep in job.dependencies):
                    outcome = Outcome("failed", error="dependency did not succeed")
                    self.store.job(task_id, key, outcome.state, 0,
                                   {**self.describe(job), "error": outcome.error})
                    done[key] = outcome
                    del pending[key]

        try:
            while pending or running:
                propagate_failures()
                for key, job in list(pending.items()):
                    if len(running) >= self.config.max_concurrent_workers:
                        break
                    if all(dep in done and done[dep].state == "succeeded" for dep in job.dependencies):
                        self.store.job(task_id, key, "ready", 0, self.describe(job))
                        running[asyncio.create_task(self.attempt(task_id, job, done))] = key
                        del pending[key]
                if running:
                    completed, _ = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
                    for worker in completed:
                        done[running.pop(worker)] = worker.result()
                elif pending:
                    before = len(pending)
                    propagate_failures()
                    if len(pending) == before:
                        raise ValueError("cycle in scheduler dependencies")
            return done
        finally:
            for worker in running:
                worker.cancel()
            await asyncio.gather(*running, return_exceptions=True)
            for job in pending.values():
                self.store.job(task_id, job.job_id, "cancelled", 0, self.describe(job))

    @staticmethod
    def describe(job):
        return {**job.metadata, "dependencies": job.dependencies}

    @staticmethod
    def stamp():
        return datetime.datetime.now().isoformat(timespec="milliseconds")

    async def attempt(self, task_id, job, outcomes):
        metadata = self.describe(job)
        started = self.stamp()
        attempt = 0
        exclusive = False
        try:
            for attempt in range(1, self.config.max_retries + 2):
                self.store.job(task_id, job.job_id, "running", attempt, {**metadata, "started": started})
                try:
                    value, metrics = await job.execute(
                        {key: outcomes[key].value for key in job.dependencies}, exclusive)
                    self.store.job(task_id, job.job_id, "succeeded", attempt,
                                   {**metadata, "metrics": metrics, "started": started, "finished": self.stamp()})
                    return Outcome("succeeded", value)
                except (InvalidOutput, CapacityError) as exc:
                    # A rejected or oversized output is deterministic: the same
                    # request would fail again. Report it at once so the caller
                    # splits the work instead of paying for identical retries.
                    info = str(exc) or type(exc).__name__
                    state = "capacity" if isinstance(exc, CapacityError) else "invalid"
                    self.store.job(task_id, job.job_id, "failed", attempt,
                                   {**metadata, "error": info, "started": started, "finished": self.stamp()})
                    return Outcome(state, error=info)
                except (ModelError, TimeoutError) as exc:
                    if attempt > self.config.max_retries:
                        info = str(exc) or type(exc).__name__
                        state = ("capacity" if isinstance(exc, CapacityError) else
                                 "invalid" if isinstance(exc, InvalidOutput) else "failed")
                        self.store.job(task_id, job.job_id, "failed", attempt, {**metadata, "error": info})
                        return Outcome(state, error=info)
                    exclusive = exclusive or isinstance(exc, CapacityError)
                    self.store.job(task_id, job.job_id, "retry_wait", attempt,
                                   {**metadata, "error": str(exc) or type(exc).__name__})
                    await asyncio.sleep(min(0.15 * 2 ** (attempt - 1), 2))
                except (ValueError, LookupError, OSError) as exc:
                    message = str(exc) or type(exc).__name__
                    self.store.job(task_id, job.job_id, "failed", attempt,
                                   {**metadata, "error": message, "started": started, "finished": self.stamp()})
                    return Outcome("failed", error=message)
        except asyncio.CancelledError:
            self.store.job(task_id, job.job_id, "cancelled", attempt, metadata)
            raise
