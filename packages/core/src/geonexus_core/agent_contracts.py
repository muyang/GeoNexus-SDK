"""Transport-neutral delegation contracts. A profile never grants permissions."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["1.0"] = "1.0"
    id: str = Field(min_length=1, max_length=120)
    domain: Literal["earth_observation", "sustainability", "learning"]
    operations: list[str] = Field(max_length=30)
    adapter: Literal["local", "bound_remote"] = "local"
    limitations: list[str] = Field(default_factory=list, max_length=20)


class AgentTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["1.0"] = "1.0"
    parent_task_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    subtask_id: str = Field(min_length=1, max_length=80)
    expected_revision: int = Field(ge=1)
    lease_epoch: int = Field(ge=1)
    agent_id: str = Field(min_length=1, max_length=120)
    idempotency_key: str = Field(min_length=1, max_length=160)
    deadline: datetime
    grant_ref: str = Field(pattern=r"^[a-f0-9]{32}$")
    input_refs: list[str] = Field(default_factory=list, max_length=8)
    budget_allocation: dict[str, Annotated[int, Field(strict=True, ge=0)]] = Field(
        default_factory=dict
    )
    depth: Literal[1] = 1


class AgentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal["1.0"] = "1.0"
    parent_task_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    subtask_id: str = Field(min_length=1, max_length=80)
    expected_revision: int = Field(ge=1)
    lease_epoch: int = Field(ge=1)
    status: Literal["completed", "failed", "needs_input", "unavailable", "cancelled"]
    artifact_refs: list[dict] = Field(default_factory=list, max_length=20)
    evidence_refs: list[str] = Field(default_factory=list, max_length=30)
    checks: list[dict] = Field(default_factory=list, max_length=100)
    uncertainties: list[str] = Field(default_factory=list, max_length=30)
    remote_job_refs: list[str] = Field(default_factory=list, max_length=8)
