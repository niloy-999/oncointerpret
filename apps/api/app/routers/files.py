from __future__ import annotations

import os
import re
import uuid

from fastapi import APIRouter, Depends, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.audit import audit
from app.core.deps import Ctx, require
from app.core.errors import ApiError
from app.db import get_db
from app.models import File, ReferenceDataset
from app.schemas import ValidateIn
from app.services.access import get_file, get_sample
from app.services.runs import latest_dataset, storage
from pipeline.adapters.reference import FastaReference
from pipeline.adapters.vcf import open_text, validate_vcf

router = APIRouter(tags=["files"])
_CTRL = re.compile(r"[\x00-\x1f\x7f/\\]")


def safe_display_name(name: str | None) -> str:
    n = _CTRL.sub("_", os.path.basename(name or "upload.vcf")).strip() or "upload.vcf"
    return n[:255]


@router.post("/samples/{sample_id}/files", status_code=201)
def upload(sample_id: uuid.UUID, file: UploadFile, request: Request, ctx: Ctx = Depends(require("file:upload")), db: Session = Depends(get_db)) -> dict:
    sample, _case = get_sample(db, ctx, sample_id)
    s, st = get_settings(), storage()
    key = st.new_key("uploads")  # server-generated; the client filename is display-only
    sha, size = st.save_stream(key, iter(lambda: file.file.read(1 << 20), b""), s.max_upload_bytes)
    try:
        with open(st.path(key), "rb") as fh:
            gz = fh.read(2) == b"\x1f\x8b"
        with open_text(st.path(key)) as t:
            first = t.readline()
        if not first.startswith("##fileformat=VCF"):
            raise ValueError("not a VCF")
    except (OSError, ValueError, UnicodeDecodeError, EOFError) as e:
        st.delete(key)
        raise ApiError(400, "NOT_A_VCF", "The file is not a readable VCF (content is checked, not the file name)") from e
    row = File(sample_id=sample.id, original_filename=safe_display_name(file.filename), storage_key=key, size_bytes=size, sha256=sha, detected_format="vcf.gz" if gz else "vcf", uploaded_by=ctx.id)
    db.add(row)
    db.flush()
    audit(db, request, ctx, "file.upload", "file", row.id, {"size_bytes": size, "format": row.detected_format})  # no filename/content in audit
    db.commit()
    return {"id": str(row.id), "filename": row.original_filename, "size_bytes": size, "sha256": sha}


@router.post("/files/{file_id}/validate")
def validate(file_id: uuid.UUID, body: ValidateIn, request: Request, ctx: Ctx = Depends(require("analysis:run")), db: Session = Depends(get_db)) -> dict:
    f, sample, _case = get_file(db, ctx, file_id)
    ref_ds = db.get(ReferenceDataset, body.reference_dataset_id) if body.reference_dataset_id else latest_dataset(db, "REFERENCE_GENOME", sample.reference_build)
    if ref_ds is None or ref_ds.kind != "REFERENCE_GENOME":
        raise ApiError(400, "NO_REFERENCE", f"No reference genome is registered for build {sample.reference_build}")
    ref = FastaReference(ref_ds.config["fasta"], ref_ds.assembly or sample.reference_build)
    try:
        rep = validate_vcf(storage().path(f.storage_key), reference=ref, declared_build=sample.reference_build, vcf_sample_name=sample.vcf_sample_name).to_dict()
    finally:
        ref.close()
    f.validation_status, f.validation_report = rep["status"], rep
    audit(db, request, ctx, "file.validate", "file", f.id, {"status": rep["status"], "n_records": rep["n_records"], "codes": sorted(rep["issue_counts"])[:20]})
    db.commit()
    return {"status": rep["status"], "n_records": rep["n_records"], "issues": [{k: i[k] for k in ("code", "severity", "message", "line")} for i in rep["issues"]]}
