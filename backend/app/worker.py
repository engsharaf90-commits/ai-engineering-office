"""Background worker: persistent task queue consumer + persistent scheduler.

Run:  python -m app.worker            (queue + scheduler)
      python -m app.worker --no-scheduler
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import socket

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import get_settings
from app.core.db import SessionLocal, session_scope
from app.models import Workflow
from app.orchestration import tasks as T
from app.orchestration.runner import automation_stopped, get_setting, recover_stale_claims, run_task

log = logging.getLogger("aieo.worker")
settings = get_settings()
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"
_stop = asyncio.Event()


# ---------------------------------------------------------------- scheduler
def scheduled_workflow(workflow_id: str, sig: str = "") -> None:
    """APScheduler entry point (module-level so it can be persisted in the job store)."""
    from app.workflows.engine import run_workflow

    with session_scope() as db:
        run_workflow(db, workflow_id, trigger="schedule")


def build_scheduler() -> BackgroundScheduler:
    sched = BackgroundScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=settings.database_url, tablename="scheduler_jobs")},
        job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600},
    )
    return sched


def sync_schedule(sched: BackgroundScheduler) -> int:
    """(Re)register cron jobs for enabled scheduled workflows using the configured office timezone."""
    with session_scope() as db:
        tz = get_setting(db, "timezone", settings.default_timezone)
        wanted = {}
        for wf in db.query(Workflow).filter(Workflow.kind == "scheduled"):
            if wf.enabled and wf.cron:
                wanted[f"wf:{wf.id}"] = (wf.id, wf.cron)
        for job in sched.get_jobs():
            if job.id.startswith("wf:") and job.id not in wanted:
                job.remove()
        for job_id, (wid, cron) in wanted.items():
            existing = sched.get_job(job_id)
            if existing is not None and existing.kwargs.get("sig") == f"{cron}|{tz}":
                continue
            trigger = CronTrigger.from_crontab(cron, timezone=tz)
            sched.add_job(scheduled_workflow, trigger, args=[wid], kwargs={"sig": f"{cron}|{tz}"}, id=job_id, replace_existing=True)
            nxt = sched.get_job(job_id).next_run_time if sched.running else None
            wf = db.get(Workflow, wid)
            wf.next_run_at = nxt
    return len(wanted)


# ---------------------------------------------------------------- queue
async def queue_loop() -> None:
    sem = asyncio.Semaphore(settings.max_concurrent_agent_runs)
    running: set[asyncio.Task] = set()
    while not _stop.is_set():
        claimed_id = None
        if sem.locked():
            await asyncio.sleep(1)
            continue
        from app.orchestration.engine import get_engine

        if not get_engine().available:
            # Do not consume tasks while the AI engine is not signed in; they wait in the queue.
            await asyncio.sleep(30)
            continue
        with session_scope() as db:
            if not automation_stopped(db):
                task = T.claim_next(db, WORKER_ID)
                claimed_id = task.id if task else None
        if claimed_id is None:
            await asyncio.sleep(3)
            continue

        async def go(tid: int) -> None:
            async with sem:
                try:
                    outcome = await run_task(tid, WORKER_ID)
                    log.info("task %s -> %s", tid, outcome)
                except Exception:  # noqa: BLE001
                    log.exception("run_task crashed for %s", tid)
                    with session_scope() as db:
                        t = db.get(T.Task, tid)
                        if t:
                            T.release(db, t, requeue=True, delay_seconds=120)

        job = asyncio.create_task(go(claimed_id))
        running.add(job)
        job.add_done_callback(running.discard)
        await asyncio.sleep(0.2)
    if running:
        await asyncio.wait(running, timeout=300)


async def main(with_scheduler: bool = True) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    with session_scope() as db:
        n = recover_stale_claims(db)
        if n:
            log.info("recovered %s stale claims", n)
    sched = None
    if with_scheduler and settings.scheduler_enabled:
        sched = build_scheduler()
        sched.start()
        log.info("scheduler: %s workflows scheduled", sync_schedule(sched))
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _stop.set)
    log.info("worker %s started", WORKER_ID)

    async def resync() -> None:
        while not _stop.is_set() and sched is not None:
            await asyncio.sleep(60)
            try:
                sync_schedule(sched)
            except Exception:  # noqa: BLE001
                log.exception("schedule sync failed")

    await asyncio.gather(queue_loop(), resync())
    if sched:
        sched.shutdown(wait=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-scheduler", action="store_true")
    args = ap.parse_args()
    asyncio.run(main(not args.no_scheduler))
