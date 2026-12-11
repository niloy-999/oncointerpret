# Workers

The background worker is the **same image as the API** running an [RQ](https://python-rq.org/) worker (see `docker-compose.yml`, service `worker`):

    rq worker onco --url redis://redis:6379/0

Jobs are `app.services.runs.execute_run(run_id)`. For development without Redis, set `ONCO_JOB_BACKEND=inline` (a thread pool inside the API process).
A run crashing never takes the worker down: failures are recorded on the run (`WORKER_ERROR`) and can be retried from the failed stage.
