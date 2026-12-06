"""Regenerate contracts/openapi.yaml and the event envelope JSON Schema from the backend code.

Usage (repository root):  python scripts/export_contracts.py
Review the git diff afterwards: any change is a shared-contract change (see docs/API_INTEGRATION.md).
"""

import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))
# Exporting the contract never needs a real database or secret.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("JWT_SECRET_KEY", "FAKE-EXPORT-ONLY-SECRET-KEY-0123456789-abcdef")

import yaml  # noqa: E402

from app.events.schemas import EventEnvelope  # noqa: E402
from app.main import app  # noqa: E402


def main() -> None:
    openapi_path = REPO_ROOT / "contracts" / "openapi.yaml"
    spec = json.loads(json.dumps(app.openapi()))
    openapi_path.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")

    schema_path = REPO_ROOT / "contracts" / "event-schemas" / "event-envelope.v1.schema.json"
    schema_path.write_text(json.dumps(EventEnvelope.model_json_schema(), indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {openapi_path.relative_to(REPO_ROOT)} and {schema_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
