"""Pydantic DTOs for the projects feature."""

from __future__ import annotations

from pydantic import BaseModel, Field

from issuedeck.core.config import BranchConfig, CustomFieldConfig, KindConfig, StatusConfig


class ProjectSummary(BaseModel):
    key: str
    name: str
    description: str
    item_count: int


class ProjectList(BaseModel):
    projects: list[ProjectSummary]


class TimeSummary(BaseModel):
    project_key: str
    unit: str = "hours"
    estimated_time: float
    time_spent: float


class ProjectDetail(BaseModel):
    key: str
    name: str
    description: str
    kinds: dict[str, KindConfig]
    statuses: dict[str, StatusConfig]
    branches: list[BranchConfig]
    #: The custom fields with their type, options, default and the kinds they belong to.
    custom_fields: dict[str, CustomFieldConfig] = Field(default_factory=dict)
