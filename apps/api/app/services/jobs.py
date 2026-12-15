from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.config import get_settings

log = logging.getLogger("oncointerpret.jobs")
_pool: ThreadPoolExecutor | None = None


def enqueue_run(run_id: str) -> str:
    """Queue a run. Backend `inline` = in-process thread pool (dev/small deployments); `rq` = Redis worker (docker compose)."""
    from app.services.runs import execute_run

    s = get_settings()
    if s.job_backend == "rq":
        try:
            from redis import Redis
            from rq import Queue, Worker

            conn = Redis.from_url(s.redis_url)
            if Worker.count(connection=conn) > 0:
                job = Queue("onco", connection=conn).enqueue("app.services.runs.execute_run", run_id, job_timeout=3600, result_ttl=3600, failure_ttl=86400)
                return f"rq:{job.id}"
            log.warning("job backend is rq but no worker is listening; running run %s inside the API process instead", run_id)
        except Exception:  # noqa: BLE001  (Redis unreachable or misconfigured)
            log.exception("job queue unavailable; running run %s inside the API process instead", run_id)
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="onco-run")
    _pool.submit(execute_run, run_id)
    return "inline"


def recover_orphaned_runs() -> int:
    """After a restart (hosts such as Render stop the process at will) runs still marked QUEUED/RUNNING have no thread behind them: start them again.
    Skipped when a real RQ worker exists, because that worker owns them."""
    from sqlalchemy import select

    from app.db import session_factory
    from app.models import AnalysisRun

    s = get_settings()
    if s.job_backend == "rq":
        try:
            from redis import Redis
            from rq import Worker

            if Worker.count(connection=Redis.from_url(s.redis_url)) > 0:
                return 0
        except Exception:  # noqa: BLE001
            pass
    with session_factory()() as db:
        ids = [str(i) for i in db.scalars(select(AnalysisRun.id).where(AnalysisRun.status.in_(("QUEUED", "RUNNING"))).order_by(AnalysisRun.created_at))]
    for rid in ids:
        enqueue_run(rid)
    if ids:
        log.warning("restarted %d interrupted analysis run(s)", len(ids))
    return len(ids)
