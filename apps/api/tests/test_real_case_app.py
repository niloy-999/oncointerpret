"""The real-data case through the API: register datasets + profile (scripts/real_case_app.py), upload the converted VCF, run with the TCGA profile. Uses look-alike fixtures."""
import argparse
import importlib.util
import json

from pipeline.tests.test_real_case import ASM, build_fixture, rc
from tests.conftest import API, REPO, wait_run

spec = importlib.util.spec_from_file_location("real_case_app", REPO / "scripts" / "real_case_app.py")
rca = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rca)


def test_real_case_runs_through_the_api(client, analyst):
    d = build_fixture()
    rc.cmd_prepare(argparse.Namespace(dir=str(d), build=ASM))
    meta = json.loads((d / "case.json").read_text())
    from app.db import session_factory
    with session_factory()() as db:
        made = rca.register_datasets(db, d, meta)
        assert rca.register_datasets(db, d, meta) == []  # idempotent
    assert len(made) == 4 and made[-1].startswith("profile ")
    profiles = client.get(f"{API}/pipeline-profiles", headers=analyst).json()["items"]
    assert [p["name"] for p in profiles][0] == "default-somatic-v1"  # the web form still defaults to the first profile by name
    prof = next(p for p in profiles if p["name"] == rca.PROFILE_NAME)
    proj = client.get(f"{API}/projects", headers=analyst).json()["items"][0]["id"]
    case = client.post(f"{API}/cases", headers=analyst, json={"project_id": proj, "case_code": "TCGA-AA-0001", "tumor_type": "Cutaneous melanoma", "disease_ontology_id": "DOID:8923"})
    assert case.status_code == 201, case.text
    s = client.post(f"{API}/cases/{case.json()['id']}/samples", headers=analyst, json={"sample_code": meta["tumor"], "sample_type": "TUMOR", "reference_build": ASM, "vcf_sample_name": meta["tumor"],
                                                                                    "normal_sample": meta["normal"], "callable_bases": meta["territory_bases"], "assay_type": "WES-derived panel", "panel_name": "onco-80-gene-panel"})
    assert s.status_code == 201, s.text
    with open(d / "case.vcf", "rb") as fh:
        up = client.post(f"{API}/samples/{s.json()['id']}/files", headers=analyst, files={"file": ("case.vcf", fh, "text/plain")})
    assert up.status_code == 201, up.text
    run = client.post(f"{API}/samples/{s.json()['id']}/analyses", headers=analyst, json={"file_id": up.json()["id"], "profile_id": prof["id"]})
    assert run.status_code == 201, run.text
    done = wait_run(client, analyst, run.json()["id"])
    assert done["status"] == "COMPLETED", done
    items = client.get(f"{API}/analyses/{done['id']}/variants", headers=analyst, params={"page_size": 100}).json()["items"]
    braf = next(v for v in items if v["gene_symbol"] == "BRAF")
    assert braf["hgvs_p"] == "p.Val600Glu" and braf["clinvar"] == "Pathogenic"
    bm = {b["biomarker_type"]: b for b in client.get(f"{API}/analyses/{done['id']}/biomarkers", headers=analyst).json()["items"]}
    assert bm["TMB"]["status"] == "AVAILABLE" and bm["TMB"]["details"]["resolved_germline_mode"] == "none_acknowledged"
