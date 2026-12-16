"""The contract every cloud adapter meets.

OtterLight's core never calls a cloud API. It asks an adapter three questions:
  1. What scopes exist? (AWS accounts and OUs, Azure subscriptions and management groups,
     GCP projects and folders), with their labels and their parent.
  2. What does each scope look like? Facts such as failing security controls, config rule
     results and resource counts.
  3. Is the adapter healthy? (`doctor`), so an empty answer is never mistaken for
     "everything is fine".
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class Scope(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str                       # "aws:123456789012", "aws:ou-ab12-cdef3456", "aws:r-ab12"
    cloud: str                    # "aws", "azure", "gcp"
    kind: str                     # "root", "group" (OU, management group, folder), "account"
    name: str = ""
    parent_id: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)


class Fact(BaseModel):
    """Something observed about a scope. References only, never resource contents."""

    model_config = ConfigDict(frozen=True)

    scope_id: str
    kind: str                     # "securityhub_control", "config_rule", "resource_type"
    ref: str                      # control ID, rule name, or resource type
    status: str = ""              # "FAILED", "NON_COMPLIANT", or "" for counts
    count: int = 1
    related: tuple[str, ...] = () # related requirements, e.g. ("NIST.800-53.r5 SI-2",)


class CloudAdapter(Protocol):
    cloud: str

    def scopes(self) -> list[Scope]: ...

    def facts(self, account_ids: list[str]) -> list[Fact]: ...

    def doctor(self) -> list[str]: ...
