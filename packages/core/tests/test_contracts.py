"""Planning and delegation contracts (transport-neutral)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from geonexus_core.agent_contracts import AgentProfile, AgentResult, AgentTask
from geonexus_core.planning import PlanningProfile, TaskSpec, check_role, profile_of

HEX = "a" * 32

RASTER = {
    "version": "1.0",
    "operation": "zonal_statistics",
    "result_role": "table",
    "input_roles": {"raster": ["analytic_raster"], "zones": ["analytic_vector"]},
    "checks": ["statistics_arithmetic", "table_rows"],
}


def test_profile_parses_and_defaults():
    profile = PlanningProfile.model_validate(RASTER)
    assert profile.result_role == "table"
    assert profile.input_roles["raster"] == ["analytic_raster"]


def test_profile_rejects_unknown_role():
    bad = dict(RASTER, result_role="raster")
    with pytest.raises(ValidationError):
        PlanningProfile.model_validate(bad)


def test_profile_of_prefers_binding_over_card():
    card = {"x-geonexus": {"planning": {"operation": "from-card", "result_role": "table"}}}
    binding = {"planning": {"operation": "from-binding", "result_role": "report"}}
    assert profile_of(card)["operation"] == "from-card"
    assert profile_of(card, binding)["operation"] == "from-binding"


def test_profile_of_returns_none_when_absent():
    assert profile_of({}) is None


def test_check_role_accepts_a_matching_result():
    upstream = {"operation": "catalogue", "result_role": "analytic_raster"}
    downstream = PlanningProfile.model_validate(RASTER).model_dump()
    check_role(upstream, downstream, "raster")  # must not raise


def test_check_role_rejects_a_footprint_where_raster_is_required():
    upstream = {"operation": "catalogue", "result_role": "footprint"}
    downstream = PlanningProfile.model_validate(RASTER).model_dump()
    with pytest.raises(ValueError) as excinfo:
        check_role(upstream, downstream, "raster")
    assert "analytic_raster" in str(excinfo.value)


def test_check_role_ignores_unlisted_parameters():
    upstream = {"operation": "x", "result_role": "footprint"}
    downstream = PlanningProfile.model_validate(RASTER).model_dump()
    check_role(upstream, downstream, "unlisted")  # must not raise


def test_task_spec_requires_identity():
    spec = TaskSpec.model_validate(
        {
            "version": "1.0",
            "id": "task-1",
            "project_id": "p",
            "conversation_id": "c",
            "revision": 1,
            "goal": "produce a seasonal outlook",
        }
    )
    assert spec.goal.startswith("produce")


def test_task_spec_rejects_unknown_status():
    with pytest.raises(ValidationError):
        TaskSpec.model_validate(
            {
                "version": "1.0",
                "id": "t",
                "project_id": "p",
                "conversation_id": "c",
                "revision": 1,
                "goal": "g",
                "status": "almost_done",
            }
        )


def test_agent_profile_defaults_to_local():
    profile = AgentProfile.model_validate(
        {"id": "agent://eo/ndvi", "domain": "earth_observation", "operations": ["ndvi"]}
    )
    assert profile.adapter == "local"


def test_agent_profile_rejects_unknown_domain():
    with pytest.raises(ValidationError):
        AgentProfile.model_validate({"id": "a", "domain": "weather", "operations": []})


def test_agent_task_requires_hex_digests():
    task = {
        "parent_task_id": HEX,
        "subtask_id": "s",
        "expected_revision": 2,
        "lease_epoch": 7,
        "agent_id": "a",
        "idempotency_key": "k",
        "deadline": "2026-12-31T00:00:00Z",
        "grant_ref": HEX,
    }
    assert AgentTask.model_validate(task).depth == 1
    with pytest.raises(ValidationError):
        AgentTask.model_validate(dict(task, parent_task_id="not-a-digest"))


def test_agent_result_status_is_enum_checked():
    good = {
        "parent_task_id": HEX,
        "subtask_id": "s",
        "expected_revision": 1,
        "lease_epoch": 1,
        "status": "completed",
        "evidence_refs": ["e1"],
    }
    assert AgentResult.model_validate(good).status == "completed"
    with pytest.raises(ValidationError):
        AgentResult.model_validate(dict(good, status="almost_done"))
