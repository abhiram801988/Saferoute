import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.events.schemas import EventEnvelope, EventType

EXAMPLE = Path(__file__).resolve().parents[2] / "contracts" / "examples" / "event_student_boarded.json"


def test_example_event_matches_envelope():
    event = EventEnvelope.model_validate(json.loads(EXAMPLE.read_text(encoding="utf-8")))
    assert event.event_type is EventType.STUDENT_BOARDED
    assert event.schema_version == "1.0"


@pytest.mark.parametrize("change", [{"event_type": "student.teleported"}, {"schema_version": "2.0"},
                                    {"unexpected": True}, {"event_id": "not-a-uuid"}])
def test_invalid_events_are_rejected(change):
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8")) | change
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(payload)
