from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RuntimeConfigInput(BaseModel):
    telegram_api_id: int | None = None
    telegram_api_hash: str | None = None
    openrouter_api_key: str | None = None
    default_model: str | None = None


class ProjectInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1_000)
    color: str = Field(
        default="#9cff57",
        pattern=r"^#[0-9a-fA-F]{6}$",
    )


class TwoFactorInput(BaseModel):
    password: str = Field(min_length=1)


class ImportInput(BaseModel):
    chat: str = Field(min_length=1, max_length=255)
    count: int = Field(default=200, ge=1, le=10_000)
    sender: str | None = Field(default=None, max_length=255)
    date_from: datetime | None = None
    date_to: datetime | None = None

    @field_validator("sender")
    @classmethod
    def empty_sender_is_none(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class PromptOptions(BaseModel):
    include_text: bool = True
    include_sender: bool = True
    include_date: bool = True
    include_message_id: bool = False
    include_engagement: bool = False
    include_reply_context: bool = False
    include_media_type: bool = False


class PromptOptionsOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")

    include_text: bool | None = None
    include_sender: bool | None = None
    include_date: bool | None = None
    include_message_id: bool | None = None
    include_engagement: bool | None = None
    include_reply_context: bool | None = None
    include_media_type: bool | None = None


class ProfileContractSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["extractor", "synthesizer"]
    input_kind: Literal["message_collection", "analysis_collection"]
    output_kind: Literal["analysis_collection"]
    output_schema_id: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )


class AnalysisInput(BaseModel):
    import_id: str
    profile_id: str | None = None
    model: str = Field(min_length=1, max_length=200)
    system_prompt: str = Field(
        default="You analyze Telegram conversations carefully and ground every claim in the supplied messages.",
        max_length=20_000,
    )
    instruction: str = Field(min_length=1, max_length=50_000)
    options: PromptOptions = Field(default_factory=PromptOptions)
    message_ids: list[int] | None = None
    limit_messages: bool = True
    message_count: int = Field(default=500)
    limit_chars: bool = True
    max_input_chars: int = Field(default=120_000)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=2_000, ge=64, le=1_000_000)
    output_mode: Literal["markdown", "structured"] | None = None
    reuse_cache: bool = True

    @model_validator(mode="after")
    def validate_enabled_limits(self) -> "AnalysisInput":
        if self.limit_messages and not 1 <= self.message_count <= 10_000:
            raise ValueError(
                "Кількість повідомлень має бути від 1 до 10000"
            )
        if self.limit_chars and not 2_000 <= self.max_input_chars <= 1_000_000:
            raise ValueError(
                "Ліміт символів має бути від 2000 до 1000000"
            )
        return self


class AnalysisProfileInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1_000)
    category: str = Field(default="custom", min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=200)
    system_prompt: str = Field(max_length=20_000)
    instruction: str = Field(min_length=1, max_length=50_000)
    options: PromptOptions = Field(default_factory=PromptOptions)
    limit_messages: bool = True
    message_count: int = Field(default=500)
    limit_chars: bool = True
    max_input_chars: int = Field(default=120_000)
    temperature: float = Field(default=0.2, ge=0, le=2)
    max_tokens: int = Field(default=2_000, ge=64, le=1_000_000)
    output_mode: Literal["markdown", "structured"] = "structured"
    evidence_rules: str = Field(default="", max_length=20_000)
    relevance_rules: str = Field(default="", max_length=20_000)
    role: Literal["extractor", "synthesizer"] = "extractor"
    input_kind: Literal["message_collection", "analysis_collection"] = (
        "message_collection"
    )
    output_kind: Literal["analysis_collection"] = "analysis_collection"
    output_schema_id: str = Field(
        default="telegram_analysis.v1",
        min_length=1,
        max_length=120,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )

    @model_validator(mode="after")
    def role_matches_input_kind(self) -> "AnalysisProfileInput":
        expected = (
            "analysis_collection"
            if self.role == "synthesizer"
            else "message_collection"
        )
        if self.input_kind != expected:
            raise ValueError(
                f"Profile role {self.role} потребує input_kind {expected}"
            )
        if self.limit_messages and not 1 <= self.message_count <= 10_000:
            raise ValueError(
                "Кількість повідомлень має бути від 1 до 10000"
            )
        if self.limit_chars and not 2_000 <= self.max_input_chars <= 1_000_000:
            raise ValueError(
                "Ліміт символів має бути від 2000 до 1000000"
            )
        return self


class WorkflowNodeInput(BaseModel):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    type: str = Field(min_length=1, max_length=80)
    label: str | None = Field(default=None, max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)


class NodeConfigBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TelegramSourceNodeConfig(NodeConfigBase):
    import_id: str | None = None
    limit_messages: bool | None = None
    message_count: int | None = Field(default=None, ge=1, le=10_000)
    limit_chars: bool | None = None
    max_input_chars: int | None = Field(default=None, ge=1_000, le=5_000_000)


class PreviousResultSourceNodeConfig(NodeConfigBase):
    analysis_id: str = Field(min_length=1, max_length=120)


class FindingCollectionSourceNodeConfig(NodeConfigBase):
    import_id: str | None = Field(default=None, max_length=120)
    analysis_id: str | None = Field(default=None, max_length=120)
    workflow_run_id: str | None = Field(default=None, max_length=120)
    schema_id: str | None = Field(
        default=None,
        max_length=120,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )
    finding_type: str | None = Field(default=None, max_length=80)
    min_confidence: float | None = Field(default=None, ge=0, le=1)
    search: str | None = Field(default=None, max_length=500)
    limit: int = Field(default=500, ge=1, le=5_000)


class MessageFilterNodeConfig(NodeConfigBase):
    keywords: list[str] = Field(default_factory=list, max_length=100)
    keyword_mode: Literal["any", "all"] = "any"
    min_length: int = Field(default=0, ge=0, le=100_000)
    sender_ids: list[int] = Field(default_factory=list, max_length=1_000)
    require_media: bool = False
    min_views: int | None = Field(default=None, ge=0)
    max_items: int | None = Field(default=None, ge=1, le=100_000)


class AnalysisProfileNodeConfig(NodeConfigBase):
    profile_id: str
    profile_version_id: str | None = None
    model: str | None = Field(default=None, max_length=200)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=64, le=1_000_000)
    limit_messages: bool | None = None
    message_count: int | None = Field(default=None, ge=1, le=10_000)
    limit_chars: bool | None = None
    max_input_chars: int | None = Field(default=None, ge=2_000, le=5_000_000)
    context_options: PromptOptionsOverride | None = None
    profile_contract: ProfileContractSnapshot | None = None


class SynthesisProfileNodeConfig(NodeConfigBase):
    profile_id: str
    profile_version_id: str | None = None
    model: str | None = Field(default=None, max_length=200)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=64, le=1_000_000)
    limit_chars: bool | None = None
    max_input_chars: int | None = Field(default=None, ge=2_000, le=5_000_000)
    max_candidates: int | None = Field(default=None, ge=1, le=100_000)
    profile_contract: ProfileContractSnapshot | None = None


class MergeFindingsNodeConfig(NodeConfigBase):
    deduplicate: bool = False
    max_items: int | None = Field(default=None, ge=1, le=100_000)


class CompareFindingsNodeConfig(NodeConfigBase):
    baseline_node_id: str | None = Field(default=None, max_length=80)
    current_node_id: str | None = Field(default=None, max_length=80)
    match_strategy: Literal["title", "title_and_type"] = "title_and_type"
    include_unchanged: bool = False
    confidence_delta: float = Field(default=0.05, ge=0, le=1)
    compare_fields: list[
        Literal[
            "summary",
            "source_refs",
            "entities",
            "event_time",
            "confidence",
            "evidence_type",
            "tags",
            "details",
        ]
    ] = Field(
        default_factory=lambda: [
            "summary",
            "source_refs",
            "entities",
            "event_time",
            "confidence",
            "evidence_type",
            "tags",
            "details",
        ],
        min_length=1,
        max_length=8,
    )


class VerifyEvidenceNodeConfig(NodeConfigBase):
    min_confidence: float = Field(default=0, ge=0, le=1)
    require_sources: bool = False
    drop_invalid_refs: bool = True


class RenderReportNodeConfig(NodeConfigBase):
    title: str | None = Field(default=None, max_length=300)
    include_branch_headings: bool = True
    include_evidence_summary: bool = False
    separator: str = Field(default="\n\n---\n\n", max_length=100)


class WorkflowEdgeInput(BaseModel):
    id: str | None = Field(default=None, max_length=160)
    source_node: str = Field(min_length=1, max_length=80)
    source_port: str = Field(default="output", min_length=1, max_length=80)
    target_node: str = Field(min_length=1, max_length=80)
    target_port: str = Field(default="input", min_length=1, max_length=80)


class WorkflowDefinitionInput(BaseModel):
    schema_version: int = Field(default=1, ge=1, le=1)
    nodes: list[WorkflowNodeInput] = Field(min_length=1, max_length=100)
    edges: list[WorkflowEdgeInput] = Field(default_factory=list, max_length=300)


class WorkflowInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1_000)
    definition: WorkflowDefinitionInput
    layout: dict[str, Any] = Field(default_factory=dict)


class WorkflowRunInput(BaseModel):
    workflow_id: str
    import_id: str
    message_ids: list[int] | None = None
    limit_messages: bool = True
    message_count: int = Field(default=500, ge=1, le=10_000)
    limit_chars: bool = True
    max_input_chars: int = Field(default=120_000, ge=2_000, le=1_000_000)
    reuse_cache: bool = True
    max_cost_usd: float | None = Field(default=None, gt=0, le=1_000)


class ExportFormat(BaseModel):
    format: Literal["json", "csv", "md"]
