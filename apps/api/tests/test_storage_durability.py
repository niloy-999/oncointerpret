"""Hosts with an ephemeral disk (Render free tier) lose stored files on restart; the database record survives. Reports must still work."""
import shutil

from app.config import get_settings
from tests.conftest import API, SYN, wait_run
from tests.test_api import _new_sample, _upload, completed_run


def wipe_storage():
    root = get_settings().storage_dir
    for d in ("uploads", "runs", "reports"):
        shutil.rmtree(root / d, ignore_errors=True)


def test_demo_report_after_disk_loss_rebuilds_from_bundled_synthetic_data(client, analyst):
    run = completed_run(client, analyst)
    wipe_storage()
    r = client.post(f"{API}/analyses/{run['id']}/reports", headers=analyst, json={"formats": ["pdf"]})
    assert r.status_code == 201, r.text
    assert client.get(f"{API}/reports/{r.json()[0]['id']}/download", headers=analyst).content[:5] == b"%PDF-"


def test_user_upload_survives_disk_loss_with_db_mirror(client, analyst, monkeypatch):
    monkeypatch.setattr(get_settings(), "storage_backend", "db_mirror")
    sid = _new_sample(client, analyst, "DURABLE-001", callable_bases=1_000_000)
    fid = _upload(client, analyst, sid, SYN / "vcf" / "tumor_only_001.vcf", "private-sample.vcf").json()["id"]  # a name that exists nowhere in the bundled data
    run = client.post(f"{API}/samples/{sid}/analyses", headers=analyst, json={"file_id": fid}).json()
    assert wait_run(client, analyst, run["id"])["status"] == "COMPLETED"
    wipe_storage()
    r = client.post(f"{API}/analyses/{run['id']}/reports", headers=analyst, json={"formats": ["pdf", "html"]})
    assert r.status_code == 201, r.text
    wipe_storage()  # the report files themselves are restored from the database too
    pdf = next(x for x in r.json() if x["format"] == "pdf")
    assert client.get(f"{API}/reports/{pdf['id']}/download", headers=analyst).content[:5] == b"%PDF-"


def test_unrecoverable_input_gives_a_clear_error(client, analyst, monkeypatch):
    monkeypatch.setattr(get_settings(), "storage_backend", "local")  # no database copy exists
    sid = _new_sample(client, analyst, "LOST-001", callable_bases=1_000_000)
    fid = _upload(client, analyst, sid, SYN / "vcf" / "tumor_only_001.vcf", "gone-forever.vcf").json()["id"]
    run = client.post(f"{API}/samples/{sid}/analyses", headers=analyst, json={"file_id": fid}).json()
    assert wait_run(client, analyst, run["id"])["status"] == "COMPLETED"
    wipe_storage()
    r = client.post(f"{API}/analyses/{run['id']}/reports", headers=analyst, json={"formats": ["pdf"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "RESULT_MISSING"
