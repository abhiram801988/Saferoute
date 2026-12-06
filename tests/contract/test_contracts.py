"""The committed contract files are the shared source of truth for the Parent and Driver app developers.

If these tests fail after an intentional API change, run `python scripts/export_contracts.py`, review the diff,
and record the change in CHANGELOG.md and docs/API_INTEGRATION.md.
"""

import json
from pathlib import Path

import pytest
import yaml

from app.core.responses import ErrorResponse, SuccessResponse
from app.events.schemas import EventEnvelope
from app.main import app
from app.schemas.auth import LoginResult
from app.schemas.dashboard import DashboardSummary

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"


def test_openapi_file_matches_application():
    committed = yaml.safe_load((CONTRACTS / "openapi.yaml").read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(app.openapi())), "contracts/openapi.yaml is out of date"


def test_event_schema_file_matches_model():
    committed = json.loads((CONTRACTS / "event-schemas" / "event-envelope.v1.schema.json").read_text(encoding="utf-8"))
    assert committed == EventEnvelope.model_json_schema()


@pytest.mark.parametrize("filename, model", [
    ("auth_login_response.json", SuccessResponse[LoginResult]),
    ("dashboard_summary_response.json", SuccessResponse[DashboardSummary]),
    ("error_response.json", ErrorResponse),
])
def test_examples_match_response_models(filename, model):
    model.model_validate(json.loads((CONTRACTS / "examples" / filename).read_text(encoding="utf-8")))


def test_all_api_paths_are_versioned():
    assert all(path.startswith("/api/v1/") for path in app.openapi()["paths"])
