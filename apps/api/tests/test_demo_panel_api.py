"""The generated demo panel works through the API, and evidence snapshots are chosen per reference build (no mixing with the synthetic fixture)."""
from tests.conftest import API, REPO, wait_run

PANEL = "ONCO-DEMO-PANEL-1"
VCF = REPO / "datasets" / "demo_panel" / "vcf"


def run_panel(client, h, code, vcf, sample_name, tumor, doid, normal=None):
    proj = client.get(f"{API}/projects", headers=h).json()["items"][0]["id"]
    case = client.post(f"{API}/cases", headers=h, json={"project_id": proj, "case_code": code, "tumor_type": tumor, "disease_ontology_id": doid})
    assert case.status_code == 201, case.text
    s = client.post(f"{API}/cases/{case.json()['id']}/samples", headers=h, json={"sample_code": sample_name, "sample_type": "TUMOR", "reference_build": PANEL, "vcf_sample_name": sample_name,
                                                                              "normal_sample": normal, "callable_bases": 1_000_000, "assay_type": "TARGETED-PANEL"})
    assert s.status_code == 201, s.text
    with open(VCF / vcf, "rb") as fh:
        up = client.post(f"{API}/samples/{s.json()['id']}/files", headers=h, files={"file": (vcf, fh, "text/plain")})
    assert up.status_code == 201, up.text
    run = client.post(f"{API}/samples/{s.json()['id']}/analyses", headers=h, json={"file_id": up.json()["id"]})
    assert run.status_code == 201, run.text
    return wait_run(client, h, run.json()["id"])


def test_panel_analysis_end_to_end(client, analyst):
    done = run_panel(client, analyst, "PANEL-CRC-0087", "crc_0087_tumor_only.vcf", "CRC-0087-T", "Colorectal cancer", "DOID:9256")
    assert done["status"] == "COMPLETED", done
    items = client.get(f"{API}/analyses/{done['id']}/variants", headers=analyst, params={"page_size": 100}).json()["items"]
    kras = next(v for v in items if v["gene_symbol"] == "KRAS")
    assert kras["hgvs_p"] == "p.Gly12Asp" and kras["candidate_level"] == "CANDIDATE_HIGH"
    bm = {b["biomarker_type"]: b for b in client.get(f"{API}/analyses/{done['id']}/biomarkers", headers=analyst).json()["items"]}
    assert bm["TMB"]["status"] == "AVAILABLE"
    rep = client.post(f"{API}/analyses/{done['id']}/reports", headers=analyst, json={"formats": ["pdf"]})
    assert rep.status_code == 201, rep.text


def test_evidence_snapshots_are_chosen_per_reference_build(client):
    from app.db import session_factory
    from app.services.runs import latest_dataset
    with session_factory()() as db:
        for asm in ("SYNTHETIC-MINI-1", PANEL):
            for provider in ("clinvar", "gnomad", "civic"):
                assert latest_dataset(db, "EVIDENCE_SNAPSHOT", asm, provider).assembly == asm
            assert latest_dataset(db, "COHORT", asm).assembly == asm
            assert latest_dataset(db, "GENE_MODEL", asm).assembly == asm
