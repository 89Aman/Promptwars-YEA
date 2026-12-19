"""Canonical Pydantic v2 models for authentication and workspace summaries."""

from typing import Literal

from pydantic import BaseModel, Field

UserRole = Literal["evaluator", "member", "guest"]


class UserPublic(BaseModel):
    """Public user representation (never includes password_hash)."""

    id: str
    email: str
    display_name: str
    role: UserRole
    is_demo_account: bool = False


class WorkspaceSummary(BaseModel):
    """Summary metadata for a user-accessible workspace."""

    id: str
    owner_user_id: str
    name: str
    workspace_type: Literal["personal", "team"]
    year: int = 2026
    is_demo: bool = False
    private_keywords: list[str] = Field(default_factory=list)
    dataset_hash: str | None = None
    event_count: int = 0
    created_at: str = ""
    updated_at: str = ""
