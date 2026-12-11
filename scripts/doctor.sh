#!/usr/bin/env bash
# Environment check. Exit code 0 even with warnings; prints what is missing and what it affects.
ok()   { printf "  [ ok ] %s\n" "$1"; }
warn() { printf "  [warn] %s\n" "$1"; }
bad()  { printf "  [FAIL] %s\n" "$1"; FAILED=1; }
FAILED=0
echo "OncoInterpret doctor"
if command -v python3 >/dev/null; then v=$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])'); python3 -c 'import sys;sys.exit(0 if sys.version_info>=(3,11) else 1)' && ok "python $v" || bad "python $v (need >= 3.11)"; else bad "python3 not found"; fi
for m in jinja2 reportlab yaml; do python3 -c "import $m" 2>/dev/null && ok "python module $m (pipeline/reports)" || warn "python module $m missing: pip install jinja2 reportlab pyyaml  (needed for reports/demo)"; done
for m in fastapi sqlalchemy alembic pydantic_settings; do python3 -c "import $m" 2>/dev/null && ok "python module $m (API)" || warn "python module $m missing: only needed to run the API outside Docker (pip install -r apps/api/requirements-dev.txt)"; done
if command -v node >/dev/null; then node -e 'process.exit(parseInt(process.versions.node)>=20?0:1)' && ok "node $(node -v)" || warn "node $(node -v) (need >= 20 for the web app)"; else warn "node not found (needed for the web app outside Docker)"; fi
if command -v docker >/dev/null; then docker compose version >/dev/null 2>&1 && ok "docker compose" || warn "docker present but 'docker compose' plugin missing"; else warn "docker not found (needed for 'make up')"; fi
command -v bcftools >/dev/null && ok "bcftools $(bcftools --version | head -1 | awk '{print $2}') (optional cross-check)" || warn "bcftools not found (optional: used only for the normalization cross-check)"
command -v vep >/dev/null && ok "ensembl-vep (optional)" || warn "ensembl-vep not found (optional: the built-in offline annotator is used for the synthetic demo; real data should use pinned VEP)"
[ -f .env ] && ok ".env present" || warn ".env missing: run 'make setup'"
avail=$(df -Pk . | awk 'NR==2{print int($4/1048576)}'); [ "$avail" -ge 5 ] && ok "free disk ${avail} GB" || warn "free disk ${avail} GB (real references/caches need much more)"
exit $FAILED
