import json

import pytest

from tests.conftest import API, DEMO_JSON, DEMO_PW, SYN, login, wait_run


def shape_ok(api, demo, path="$"):
    """Every key the UI/demo contract has must exist in the live API response (extra API keys are allowed)."""
    if isinstance(demo, dict):
        assert isinstance(api, dict), f"{path}: expected object"
        for k, v in demo.items():
            assert k in api, f"{path}.{k} missing from API response"
            # these objects list only what occurred in that particular record, so their keys are data, not contract
            if k not in ("payload", "excluded") and not k.startswith("by_") and v is not None and api[k] is not None:
                shape_ok(api[k], v, f"{path}.{k}")
    elif isinstance(demo, list) and demo and isinstance(api, list) and api:
        shape_ok(api[0], demo[0], f"{path}[0]")


def demo(name):
    return json.loads((DEMO_JSON / name).read_text())


def completed_run(client, h, case="CASE-DEMO-002"):
    items = client.get(f"{API}/analyses", headers=h, params={"q": case}).json()["items"]
    return next(a for a in items if a["status"] == "COMPLETED")


# ---------------------------------------------------------------- auth
def test_health_and_public_info(client):
    assert client.get("/health").json() == {"status": "ok"}
    info = client.get(f"{API}/system/info").json()
    assert info["db"] == "ok" and "Research use only" in info["research_use_notice"]


def test_login_generic_failure_and_me(client):
    r = client.post(f"{API}/auth/login", json={"email": "nobody@example.org", "password": "whatever-password"})
    r2 = client.post(f"{API}/auth/login", json={"email": "analyst@example.org", "password": "wrong-password-123"})
    assert r.status_code == r2.status_code == 401
    assert r.json()["error"]["message"] == r2.json()["error"]["message"]  # no user enumeration
    h = login(client, "analyst@example.org")
    me = client.get(f"{API}/auth/me", headers=h).json()
    assert me["roles"] == ["analyst"] and "analysis:run" in me["permissions"]


def test_unauthenticated_and_tampered_tokens_rejected(client, analyst):
    assert client.get(f"{API}/variants").status_code == 401
    bad = {"Authorization": analyst["Authorization"][:-3] + "abc"}
    assert client.get(f"{API}/variants", headers=bad).status_code == 401


def test_account_lockout(client, admin):
    r = client.post(f"{API}/admin/users", headers=admin, json={"email": "lock@example.org", "full_name": "Lock Test", "role": "viewer", "password": "Lock-Test-Passphrase-1"})
    assert r.status_code == 201
    for _ in range(5):
        assert client.post(f"{API}/auth/login", json={"email": "lock@example.org", "password": "wrong-wrong-wrong"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "lock@example.org", "password": "Lock-Test-Passphrase-1"}).status_code == 401


def test_error_envelope_has_request_id(client):
    r = client.post(f"{API}/auth/login", json={"email": "not-an-email", "password": "x"})
    assert r.status_code == 422
    assert set(r.json()["error"]) >= {"code", "message", "request_id"} and r.headers["X-Request-ID"]


# ---------------------------------------------------------------- RBAC & isolation
def test_viewer_is_read_only(client, viewer, admin):
    assert client.get(f"{API}/variants", headers=viewer).status_code == 200
    proj = client.get(f"{API}/projects", headers=viewer).json()["items"][0]["id"]
    assert client.post(f"{API}/cases", headers=viewer, json={"project_id": proj, "case_code": "NOPE-1"}).status_code == 403
    assert client.get(f"{API}/admin/users", headers=viewer).status_code == 403
    assert client.get(f"{API}/admin/audit", headers=viewer).status_code == 403


def test_review_requires_reviewer_and_rationale(client, analyst, reviewer):
    v = client.get(f"{API}/variants", headers=reviewer, params={"review_status": "PENDING_REVIEW", "page_size": 1}).json()["items"][0]
    body = {"review_status": "REVIEWED", "tier": "Tier II", "classification": "Likely oncogenic", "rationale": "Supported by two independent records; caveats noted."}
    assert client.post(f"{API}/variants/{v['id']}/reviews", headers=analyst, json=body).status_code == 403
    assert client.post(f"{API}/variants/{v['id']}/reviews", headers=reviewer, json={**body, "rationale": "short"}).status_code == 422
    assert client.post(f"{API}/variants/{v['id']}/reviews", headers=reviewer, json=body).status_code == 201
    d = client.get(f"{API}/variants/{v['id']}", headers=reviewer).json()
    assert d["review_status"] == "REVIEWED" and d["reviews"][0]["rationale"] == body["rationale"] and d["reviews"][0]["reviewed_by"] == "Demo Reviewer"


def test_project_isolation(client, admin, analyst):
    p = client.post(f"{API}/projects", headers=admin, json={"name": "Isolated project", "description": "x"}).json()
    c = client.post(f"{API}/cases", headers=admin, json={"project_id": p["id"], "case_code": "ISO-001"}).json()
    assert client.get(f"{API}/cases/{c['id']}", headers=analyst).status_code == 404  # existence not disclosed
    assert "ISO-001" not in [x["case_code"] for x in client.get(f"{API}/cases", headers=analyst).json()["items"]]
    assert client.get(f"{API}/cases/{c['id']}", headers=admin).status_code == 200


# ---------------------------------------------------------------- upload -> validate -> run -> report
def _new_sample(client, h, code, build="SYNTHETIC-MINI-1", **extra):
    proj = client.get(f"{API}/projects", headers=h).json()["items"][0]["id"]
    case = client.post(f"{API}/cases", headers=h, json={"project_id": proj, "case_code": code, "tumor_type": "Synthetic carcinoma (demo)", "disease_ontology_id": "SYNTHETIC:0001"})
    assert case.status_code == 201, case.text
    s = client.post(f"{API}/cases/{case.json()['id']}/samples", headers=h, json={"sample_code": "S-1", "sample_type": "TUMOR", "reference_build": build, "vcf_sample_name": extra.get("vcf_sample_name", "SAMPLE-TUMOR-001"), **{k: v for k, v in extra.items() if k != "vcf_sample_name"}})
    assert s.status_code == 201, s.text
    return s.json()["id"]


def _upload(client, h, sid, path, name="x.vcf"):
    with open(path, "rb") as fh:
        return client.post(f"{API}/samples/{sid}/files", headers=h, files={"file": (name, fh, "text/plain")})


def test_full_flow_upload_validate_run_report(client, analyst, viewer):
    sid = _new_sample(client, analyst, "FLOW-001", callable_bases=1_000_000)
    up = _upload(client, analyst, sid, SYN / "vcf" / "tumor_only_001.vcf", "../../evil name.vcf")
    assert up.status_code == 201 and "/" not in up.json()["filename"]
    fid = up.json()["id"]
    val = client.post(f"{API}/files/{fid}/validate", headers=analyst, json={}).json()
    assert val["status"] in ("VALID", "VALID_WITH_WARNINGS"), val
    run = client.post(f"{API}/samples/{sid}/analyses", headers=analyst, json={"file_id": fid}).json()
    again = client.post(f"{API}/samples/{sid}/analyses", headers=analyst, json={"file_id": fid}).json()
    assert again["id"] == run["id"]  # idempotent
    done = wait_run(client, analyst, run["id"])
    assert done["status"] == "COMPLETED" and done["n_variants"] == 20
    assert [s["status"] for s in done["stages"]] == ["SUCCEEDED"] * 8
    bm = {b["biomarker_type"]: b for b in client.get(f"{API}/analyses/{run['id']}/biomarkers", headers=analyst).json()["items"]}
    assert bm["TMB"]["status"] == "AVAILABLE" and bm["MSI"]["status"] == "NOT_AVAILABLE"
    assert bm["TMB"]["details"]["resolved_germline_mode"] == "population_db"  # tumor-only: filtered by gnomAD, no matched normal
    reps = client.post(f"{API}/analyses/{run['id']}/reports", headers=analyst, json={"formats": ["pdf", "csv", "html"]})
    assert reps.status_code == 201
    by = {r["format"]: r for r in reps.json()}
    pdf = client.get(f"{API}/reports/{by['pdf']['id']}/download", headers=viewer)
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert client.get(f"{API}/reports/{by['csv']['id']}/download", headers=viewer).status_code == 403  # raw export restricted
    prev = client.get(f"{API}/reports/{by['html']['id']}/preview", headers=viewer)
    assert prev.status_code == 200 and "default-src 'none'" in prev.headers["content-security-policy"]


def test_upload_rejects_non_vcf_and_invalid_vcf_cannot_run(client, analyst, tmp_path):
    sid = _new_sample(client, analyst, "BAD-001")
    junk = tmp_path / "junk.vcf"
    junk.write_text("this is not a vcf\n")
    assert _upload(client, analyst, sid, junk).json()["error"]["code"] == "NOT_A_VCF"
    up = _upload(client, analyst, sid, SYN / "vcf" / "invalid" / "ref_mismatch.vcf")
    val = client.post(f"{API}/files/{up.json()['id']}/validate", headers=analyst, json={}).json()
    assert val["status"] == "INVALID" and "E_REF_MISMATCH" in {i["code"] for i in val["issues"]}
    r = client.post(f"{API}/samples/{sid}/analyses", headers=analyst, json={"file_id": up.json()["id"]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "FILE_INVALID"


def test_build_mismatch_is_blocked(client, analyst):
    sid = _new_sample(client, analyst, "BUILD-001", build="GRCh38")
    up = _upload(client, analyst, sid, SYN / "vcf" / "tumor_only_001.vcf")
    r = client.post(f"{API}/files/{up.json()['id']}/validate", headers=analyst, json={})
    assert r.status_code == 400 and r.json()["error"]["code"] == "NO_REFERENCE"  # no GRCh38 reference registered: never silently substituted


def test_failed_demo_run_reports_validation_errors(client, admin):
    failed = client.get(f"{API}/analyses", headers=admin, params={"status": "FAILED"}).json()["items"][0]
    d = client.get(f"{API}/analyses/{failed['id']}", headers=admin).json()
    assert d["error"]["code"] == "VALIDATION_FAILED" and d["stages"][1]["status"] == "FAILED" and d["stages"][2]["status"] == "PENDING"
    assert any(i["code"] == "E_REF_MISMATCH" for i in d["validation"]["issues"])


# ---------------------------------------------------------------- data views
def test_variant_listing_filters_sort_and_detail(client, viewer):
    run = completed_run(client, viewer)
    allv = client.get(f"{API}/analyses/{run['id']}/variants", headers=viewer).json()
    passed = client.get(f"{API}/analyses/{run['id']}/variants", headers=viewer, params={"filter_status": "PASS"}).json()
    assert allv["total"] == run["n_variants"] and passed["total"] <= allv["total"]
    top = allv["items"][0]
    assert top["points"] == max(v["points"] for v in allv["items"])
    d = client.get(f"{API}/variants/{top['id']}", headers=viewer).json()
    assert d["evidence"] and all(e["source_release"] and e["retrieved_at"] for e in d["evidence"])  # provenance on every record
    assert client.get(f"{API}/variants", headers=viewer, params={"q": "SYNG1"}).json()["total"] > 0
    assert client.get(f"{API}/variants", headers=viewer, params={"analysis_id": "not-a-uuid"}).status_code == 422


def test_search_and_wildcards_are_escaped(client, viewer):
    assert client.get(f"{API}/search", headers=viewer, params={"q": "SYNG"}).json()["genes"]
    assert client.get(f"{API}/search", headers=viewer, params={"q": "%%"}).json()["genes"] == []  # '%' is literal, not a wildcard


def test_audit_log_records_actions_without_content(client, admin):
    items = client.get(f"{API}/admin/audit", headers=admin, params={"page_size": 200}).json()["items"]
    actions = {a["action"] for a in items}
    assert {"auth.login", "auth.login_failed", "file.upload", "report.generate", "review.create"} <= actions
    assert not any("evil" in a["detail"] or ".vcf" in a["detail"].lower() for a in items)  # filenames never audited


# ---------------------------------------------------------------- contract parity with the UI's demo data
@pytest.mark.parametrize("path,demo_file", [("/analyses", "analyses.json"), ("/variants", "variants.json"), ("/cases", "cases.json"), ("/evidence", "evidence.json"), ("/evidence/sources", "evidence/sources.json"),
                                            ("/projects", "projects.json"), ("/pipeline-profiles", "pipeline-profiles.json"), ("/reference-datasets", "reference-datasets.json")])
def test_list_contract(client, admin, path, demo_file):
    shape_ok(client.get(f"{API}{path}", headers=admin).json(), demo(demo_file))


def test_dashboard_contract(client, admin):
    shape_ok(client.get(f"{API}/dashboard/summary", headers=admin).json(), demo("dashboard/summary.json"))


def test_detail_contracts(client, admin):
    run = completed_run(client, admin)
    d_demo = next((DEMO_JSON / "analyses").glob("*.json"))
    shape_ok(client.get(f"{API}/analyses/{run['id']}", headers=admin).json(), json.loads(d_demo.read_text()))
    v = client.get(f"{API}/analyses/{run['id']}/variants", headers=admin).json()["items"][0]
    shape_ok(client.get(f"{API}/variants/{v['id']}", headers=admin).json(), json.loads(next((DEMO_JSON / "variants").glob("*.json")).read_text()))
    c = client.get(f"{API}/cases", headers=admin).json()["items"][0]
    shape_ok(client.get(f"{API}/cases/{c['id']}", headers=admin).json(), json.loads(next((DEMO_JSON / "cases").glob("*.json")).read_text()))


def test_dashboard_numbers_are_derived_from_data(client, admin):
    s = client.get(f"{API}/dashboard/summary", headers=admin).json()
    runs = client.get(f"{API}/analyses", headers=admin, params={"page_size": 200}).json()["items"]
    done = [r for r in runs if r["status"] == "COMPLETED"]
    failed = [r for r in runs if r["status"] == "FAILED"]
    sr = s["totals"]["success_rate"]
    assert (sr["completed"], sr["failed"], sr["denominator"]) == (len(done), len(failed), len(done) + len(failed))
    assert s["totals"]["analyses"]["delta_pct"] is None or isinstance(s["totals"]["analyses"]["delta_pct"], float)
    assert sum(s["series"]["analyses"]) == s["totals"]["analyses"]["value"]
    assert {i["name"]: i["status"] for i in s["totals"]["sources"]["items"]}["OncoKB"] == "LICENSE_REQUIRED"


def test_notes_are_separate_from_review_decisions(client, analyst, viewer):
    v = client.get(f"{API}/variants", headers=analyst, params={"page_size": 1}).json()["items"][0]
    assert client.post(f"{API}/variants/{v['id']}/notes", headers=viewer, json={"note": "viewer should not write"}).status_code == 403
    assert client.post(f"{API}/variants/{v['id']}/notes", headers=analyst, json={"note": "Check coverage in the matched normal."}).status_code == 201
    d = client.get(f"{API}/variants/{v['id']}", headers=analyst).json()
    assert d["notes"][0]["note"].startswith("Check coverage") and d["review_status"] == v["review_status"]  # a note never changes review status


def test_update_project_case_sample(client, admin, analyst):
    p = client.post(f"{API}/projects", headers=admin, json={"name": "Patch project", "description": "a"}).json()
    assert client.patch(f"{API}/projects/{p['id']}", headers=analyst, json={"description": "b"}).status_code == 403
    assert client.patch(f"{API}/projects/{p['id']}", headers=admin, json={"description": "b"}).json()["description"] == "b"
    sid = _new_sample(client, analyst, "PATCH-001")
    case_id = client.get(f"{API}/cases", headers=analyst, params={"q": "PATCH-001"}).json()["items"][0]["id"]
    assert client.patch(f"{API}/cases/{case_id}", headers=analyst, json={"tumor_type": "Updated type"}).json()["tumor_type"] == "Updated type"
    assert client.patch(f"{API}/samples/{sid}", headers=analyst, json={"callable_bases": 2_000_000}).json()["callable_bases"] == 2_000_000
    up = _upload(client, analyst, sid, SYN / "vcf" / "tumor_only_001.vcf")
    run = client.post(f"{API}/samples/{sid}/analyses", headers=analyst, json={"file_id": up.json()["id"]}).json()
    wait_run(client, analyst, run["id"])
    r = client.patch(f"{API}/samples/{sid}", headers=analyst, json={"reference_build": "GRCh38"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "BUILD_LOCKED"  # builds are never mixed after runs exist
