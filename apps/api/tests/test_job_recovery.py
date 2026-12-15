"""Runs must not stay 'Pending' forever: no RQ worker -> run inline; interrupted runs are restarted after a restart."""
from app.config import get_settings
from app.services import jobs
from tests.conftest import API, SYN, wait_run
from tests.test_api import _new_sample, _upload


def make_run(client, h, code, monkeypatch):
    sid = _new_sample(client, h, code, callable_bases=1_000_000)
    fid = _upload(client, h, sid, SYN / "vcf" / "tumor_only_001.vcf", "r.vcf").json()["id"]
    monkeypatch.setattr("app.routers.analyses.enqueue_run", lambda _id: "dropped")  # simulate a job that never got a thread/worker
    run = client.post(f"{API}/samples/{sid}/analyses", headers=h, json={"file_id": fid}).json()
    assert client.get(f"{API}/analyses/{run['id']}", headers=h).json()["status"] == "QUEUED"
    return run


def test_interrupted_runs_are_restarted_on_startup(client, analyst, monkeypatch):
    run = make_run(client, analyst, "RECOVER-001", monkeypatch)
    assert jobs.recover_orphaned_runs() >= 1
    assert wait_run(client, analyst, run["id"])["status"] == "COMPLETED"


def test_rq_without_worker_falls_back_to_inline(client, analyst, monkeypatch):
    monkeypatch.setattr(get_settings(), "job_backend", "rq")
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")  # nothing listens here: Redis unavailable
    run = make_run(client, analyst, "RECOVER-002", monkeypatch)
    monkeypatch.undo()  # restore the real enqueue_run, keep nothing else
    monkeypatch.setattr(get_settings(), "job_backend", "rq")
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")
    assert jobs.enqueue_run(run["id"]) == "inline"
    assert wait_run(client, analyst, run["id"])["status"] == "COMPLETED"
