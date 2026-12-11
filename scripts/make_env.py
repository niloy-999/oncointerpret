#!/usr/bin/env python3
"""Create .env from .env.example with strong random secrets. Never overwrites an existing .env."""
import secrets
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env, ex = root / ".env", root / ".env.example"
if env.exists():
    print(".env already exists: leaving it untouched")
    sys.exit(0)
vals = {"POSTGRES_PASSWORD": secrets.token_urlsafe(24), "ONCO_SECRET_KEY": secrets.token_urlsafe(48), "ONCO_ADMIN_PASSWORD": secrets.token_urlsafe(18), "ONCO_DEMO_PASSWORD": secrets.token_urlsafe(18)}
out = []
for line in ex.read_text().splitlines():
    k = line.split("=", 1)[0]
    out.append(f"{k}={vals[k]}" if k in vals else line)
env.write_text("\n".join(out) + "\n")
env.chmod(0o600)
print("Created .env (mode 600) with random secrets.")
print(f"  Admin login : {__import__('re').search(r'ONCO_ADMIN_EMAIL=(.*)', ex.read_text()).group(1)} / (see ONCO_ADMIN_PASSWORD in .env)")
print("  Demo users  : analyst@example.org, reviewer@example.org, viewer@example.org / (see ONCO_DEMO_PASSWORD in .env)")
