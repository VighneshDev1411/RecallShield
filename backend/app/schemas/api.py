import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.retrieval.planner import Strategy


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class ErrorBody(ApiModel):
    code: str
    message: str
    trace_id: str
    details: dict[str, Any] | None = None


class ErrorResponse(ApiModel):
    error: ErrorBody


class SearchMetadata(ApiModel):
    query_text: str = Field(default="", max_length=500)
    confirmed_brand: str | None = Field(default=None, max_length=120)
    confirmed_model: str | None = Field(default=None, max_length=120)
    confirmed_upc: str | None = Field(default=None, max_length=32)
    confirmed_serial: str | None = Field(default=None, max_length=120)
    suggested_model: str | None = Field(default=None, max_length=120)
    purchase_date: date | None = None
    region: str | None = Field(default=None, max_length=8)
    category_filter: str | None = Field(default=None, max_length=120)
    date_from: date | None = None
    date_to: date | None = None
    top_k: int = Field(default=10, ge=1, le=30)
    strategy: Strategy = Strategy.ADAPTIVE
    receipt_line: bool = False

    @field_validator(
        "query_text",
        "confirmed_brand",
        "confirmed_model",
        "confirmed_upc",
        "confirmed_serial",
        "suggested_model",
        "region",
        "category_filter",
    )
    @classmethod
    def strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped or value == "" else None

    @model_validator(mode="after")
    def date_range(self) -> "SearchMetadata":
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to")
        return self


class ChannelReport(ApiModel):
    name: str
    depth: int
    weight: float
    status: str
    hits: int
    raw_hits: int
    stale_dropped: int
    notice_expansions: int
    latency_ms: float
    widened: bool
    error: str | None


class EvidenceItem(ApiModel):
    field: str
    outcome: Literal["TRUE", "FALSE", "UNKNOWN"]
    reason: str
    user_value: str | None = None
    source_criterion: str | None = None
    rule_id: str | None = None
    group_id: str | None = None
    review_status: str | None = None
    source_excerpt: str | None = None
    action_url: str | None = None


class ExactEvidenceItem(ApiModel):
    kind: str
    match_type: str
    raw_value: str
    evidence_text: str
    provenance: str
    trust: str


class SearchResult(ApiModel):
    recall_id: uuid.UUID
    product_id: uuid.UUID
    recall_number: str | None
    title: str
    notice_title: str
    brand: str | None
    model_display: list[str]
    image_url: str | None
    image_association: str | None
    image_expanded_from_notice: bool
    source_url: str | None
    recall_date: date | None
    hazard_summary: str
    remedy_summary: str
    fusion_score: float
    channel_ranks: dict[str, int]
    channel_scores: dict[str, float]
    exact_match: str | None
    exact_evidence: list[ExactEvidenceItem]
    match_status: str
    candidate_strength: str
    evidence: list[EvidenceItem]
    missing_fields: list[str]
    tier: int


class SourceSnapshot(ApiModel):
    snapshot_id: str | None
    snapshot_hash: str | None
    last_ingested_at: datetime | None
    coverage: dict[str, Any] | None


class SearchResponse(ApiModel):
    trace_id: str
    strategy: str
    planner_branch: str
    channels: list[ChannelReport]
    normalized_weights: dict[str, float]
    filters_applied: dict[str, Any]
    timings_ms: dict[str, float]
    partial: bool
    truncated: bool
    warnings: list[str]
    widening: dict[str, Any]
    exact: dict[str, Any]
    stale_discarded: int
    source_snapshot: SourceSnapshot
    facts_used: dict[str, Any]
    results: list[SearchResult]


class RecallImageOut(ApiModel):
    id: uuid.UUID
    url: str | None
    source_url: str
    caption: str
    association_status: str
    fetch_status: str
    product_id: uuid.UUID | None


class RuleOut(ApiModel):
    id: uuid.UUID
    group_id: str
    kind: str
    operator: str
    value: dict[str, Any]
    required: bool
    source_excerpt: str
    provenance: str
    review_status: str
    coverage_complete: bool


class IdentifierOut(ApiModel):
    kind: str
    raw_value: str
    normalized_value: str
    evidence_text: str
    provenance: str
    trust: str
    association: str


class ProductOut(ApiModel):
    id: uuid.UUID
    name: str
    description: str
    category: str | None
    brand: str | None
    model_text: str
    units: str | None
    is_notice_fallback: bool
    active: bool
    identifiers: list[IdentifierOut]
    rules: list[RuleOut]


class RecallDetail(ApiModel):
    id: uuid.UUID
    source: str
    source_id: str
    recall_number: str | None
    title: str
    description: str
    source_url: str | None
    recall_date: date | None
    last_publish_date: date | None
    hazard_summary: str
    remedy_summary: str
    details: dict[str, Any]
    revision: int
    indexed_revision: int | None
    products: list[ProductOut]
    images: list[RecallImageOut]
    last_synced_at: datetime | None


class RecallSummary(ApiModel):
    id: uuid.UUID
    source_id: str
    recall_number: str | None
    title: str
    recall_date: date | None
    hazard_summary: str
    image_url: str | None
    product_count: int


class RecallFeed(ApiModel):
    items: list[RecallSummary]
    next_offset: int | None
    total: int


class LoginRequest(ApiModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class MeResponse(ApiModel):
    id: uuid.UUID
    email: str
    is_demo: bool
    inventory_count: int
    unread_notifications: int


class InventoryCreate(ApiModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    brand: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    upc: str | None = Field(default=None, max_length=32)
    serial: str | None = Field(default=None, max_length=120)
    purchase_date: date | None = None
    category: str | None = Field(default=None, max_length=120)
    opt_in: bool = False


class InventoryPatch(ApiModel):
    expected_revision: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    brand: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    upc: str | None = Field(default=None, max_length=32)
    serial: str | None = Field(default=None, max_length=120)
    purchase_date: date | None = None
    category: str | None = Field(default=None, max_length=120)
    opt_in: bool | None = None


class InventoryItemOut(ApiModel):
    id: uuid.UUID
    name: str
    description: str
    brand: str | None
    model: str | None
    upc: str | None
    upc_valid: bool | None
    serial_masked: str | None
    has_serial: bool
    purchase_date: date | None
    category: str | None
    has_image: bool
    image_url: str | None
    opt_in: bool
    is_synthetic: bool
    revision: int
    index_status: str
    indexed_revision: int | None
    active_matches: int
    created_at: datetime
    updated_at: datetime


class InventoryPage(ApiModel):
    items: list[InventoryItemOut]
    next_cursor: str | None


class MatchOut(ApiModel):
    id: uuid.UUID
    recall_id: uuid.UUID
    product_id: uuid.UUID
    recall_title: str
    product_name: str
    source_url: str | None
    recall_date: date | None
    recall_revision: int
    item_revision: int
    status: str
    direction: str
    candidate_strength: str
    evidence: list[dict[str, Any]]
    trace: dict[str, Any]
    superseded: bool
    created_at: datetime


class MatchPage(ApiModel):
    items: list[MatchOut]
    next_cursor: str | None


class NotificationOut(ApiModel):
    id: uuid.UUID
    status: str
    read: bool
    created_at: datetime
    superseded: bool
    item_id: uuid.UUID
    item_name: str
    item_is_synthetic: bool
    recall_id: uuid.UUID
    recall_title: str
    recall_number: str | None
    source_url: str | None
    recall_date: date | None
    product_name: str
    candidate_strength: str
    evidence: list[dict[str, Any]]


class NotificationPage(ApiModel):
    items: list[NotificationOut]
    next_cursor: str | None
    unread_count: int


class NotificationPatch(ApiModel):
    read: bool


class OcrSuggestion(ApiModel):
    kind: str
    value: str
    evidence: str


class OcrResponse(ApiModel):
    available: bool
    lines: list[str]
    suggestions: list[OcrSuggestion]
    note: str
