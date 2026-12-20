"""Marketplace response/request schemas (split from routes.py)."""

from __future__ import annotations

import uuid
from typing import (
    Any,
    Optional,
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)


class RequirementRead(BaseModel):
    kind: str
    key: str
    label: str
    status: str
    message: str
    blocking: bool


class ListingRead(BaseModel):
    slug: str
    name: str
    category: str
    summary: str
    icon: str
    tags: list[str]
    author: str
    featured: bool
    installed: bool = False
    installable: bool = True
    requirements: list[RequirementRead] = Field(default_factory=list)
    rating: float = 0.0
    review_count: int = 0


class ListingDetail(ListingRead):
    blueprint: dict[str, Any]


class ReviewRead(BaseModel):
    id: uuid.UUID
    listing_slug: str
    rating: int
    title: Optional[str] = None
    body: Optional[str] = None
    author: str
    is_mine: bool = False
    created_at: Any


class ReviewCreate(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    title: Optional[str] = Field(default=None, max_length=160)
    body: Optional[str] = Field(default=None, max_length=4000)


class ReviewListResponse(BaseModel):
    average: float
    count: int
    distribution: dict[int, int]
    my_review: Optional[ReviewRead] = None
    reviews: list[ReviewRead]


class InstallationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    listing_slug: str
    listing_name: str
    category: str
    status: str
    agent_id: Optional[uuid.UUID] = None
    created_at: Any


class InstallResponse(BaseModel):
    installation: InstallationRead
    agent_id: Optional[uuid.UUID] = None
    workflow_id: Optional[uuid.UUID] = None
    requirements: list[RequirementRead] = Field(default_factory=list)
