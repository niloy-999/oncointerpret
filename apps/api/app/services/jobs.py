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
        from redis import Redis
        from rq import Queue

        job = Queue("onco", connection=Redis.from_url(s.redis_url)).enqueue("app.services.runs.execute_run", run_id, job_timeout=3600, result_ttl=3600, failure_ttl=86400)
        return f"rq:{job.id}"
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="onco-run")
    _pool.submit(execute_run, run_id)
    return "inline"
