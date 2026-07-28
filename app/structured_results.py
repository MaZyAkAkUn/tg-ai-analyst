from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


MAX_FINDINGS = 60
MAX_SOURCE_REFS_PER_FINDING = 12
MAX_ENTITIES_PER_FINDING = 24
MAX_TAGS_PER_FINDING = 12
MAX_DERIVED_REFS_PER_FINDING = 24
SCHEMA_REGISTRY_VERSION = 3


class StructuredResultError(ValueError):
    """A model response that cannot safely become a structured report."""


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=500)
    summary: str = Field(min_length=1, max_length=10_000)
    source_refs: list[str] = Field(
        max_length=MAX_SOURCE_REFS_PER_FINDING,
    )
    entities: list[str] = Field(
        max_length=MAX_ENTITIES_PER_FINDING,
    )
    event_time: str | None
    confidence: float = Field(ge=0, le=1)
    evidence_type: Literal[
        "explicit_fact",
        "reported_claim",
        "inference",
        "speculation",
    ]
    tags: list[str] = Field(
        max_length=MAX_TAGS_PER_FINDING,
    )


class StructuredAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overview: str = Field(min_length=1, max_length=20_000)
    findings: list[Finding] = Field(
        max_length=MAX_FINDINGS,
    )


class EventFinding(Finding):
    time_status: Literal["known", "approximate", "unknown"]
    time_basis: str = Field(min_length=1, max_length=2_000)
    location: str | None = Field(max_length=500)
    participants: list[str] = Field(
        max_length=MAX_ENTITIES_PER_FINDING,
    )


class EventAnalysis(StructuredAnalysis):
    findings: list[EventFinding] = Field(
        max_length=MAX_FINDINGS,
    )


class ClaimFinding(Finding):
    claimant: str = Field(min_length=1, max_length=500)
    claim: str = Field(min_length=1, max_length=6_000)
    attribution: Literal["direct", "reported", "inferred", "unknown"]
    claim_status: Literal[
        "unverified",
        "supported",
        "contradicted",
        "mixed",
        "withdrawn",
    ]


class ClaimAnalysis(StructuredAnalysis):
    findings: list[ClaimFinding] = Field(
        max_length=MAX_FINDINGS,
    )


class TaskFinding(Finding):
    owner: str | None = Field(max_length=500)
    deadline: str | None = Field(max_length=500)
    status: Literal[
        "proposed",
        "open",
        "in_progress",
        "blocked",
        "done",
        "cancelled",
        "unknown",
    ]
    priority: Literal["critical", "high", "medium", "low", "unknown"]
    deliverable: str = Field(min_length=1, max_length=6_000)


class TaskAnalysis(StructuredAnalysis):
    findings: list[TaskFinding] = Field(
        max_length=MAX_FINDINGS,
    )


class InsightScores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    usefulness: float = Field(ge=0, le=1)
    novelty: float = Field(ge=0, le=1)
    specificity: float = Field(ge=0, le=1)
    evidence_strength: float = Field(ge=0, le=1)
    actionability: float = Field(ge=0, le=1)
    transferability: float = Field(ge=0, le=1)
    risk_if_wrong: float = Field(ge=0, le=1)


class InsightCandidateFinding(Finding):
    context: str = Field(min_length=1, max_length=4_000)
    recommendation: str | None = Field(max_length=4_000)
    limitations: str | None = Field(max_length=4_000)
    scores: InsightScores


class InsightCandidateAnalysis(StructuredAnalysis):
    findings: list[InsightCandidateFinding] = Field(
        max_length=MAX_FINDINGS,
    )


class InsightFinding(InsightCandidateFinding):
    significance: str = Field(min_length=1, max_length=4_000)
    alternative_explanations: list[str] = Field(
        max_length=8,
    )
    verification_needs: list[str] = Field(
        max_length=8,
    )
    time_horizon: Literal[
        "immediate",
        "short_term",
        "medium_term",
        "long_term",
        "unknown",
    ]
    derived_from: list[str] = Field(
        max_length=MAX_DERIVED_REFS_PER_FINDING,
    )


class InsightAnalysis(StructuredAnalysis):
    findings: list[InsightFinding] = Field(
        max_length=25,
    )


class ComparisonFinding(Finding):
    change_type: Literal["added", "removed", "changed", "unchanged"]
    baseline_finding_id: str | None = Field(max_length=120)
    current_finding_id: str | None = Field(max_length=120)
    changed_fields: list[str] = Field(max_length=32)
    derived_from: list[str] = Field(
        max_length=MAX_DERIVED_REFS_PER_FINDING,
    )


class ComparisonAnalysis(StructuredAnalysis):
    findings: list[ComparisonFinding] = Field(
        max_length=MAX_FINDINGS,
    )


@dataclass(frozen=True)
class SchemaSpec:
    schema_id: str
    title: str
    section_title: str
    result_model: type[StructuredAnalysis]
    description: str


SCHEMA_REGISTRY: dict[str, SchemaSpec] = {
    "telegram_analysis.v1": SchemaSpec(
        schema_id="telegram_analysis.v1",
        title="Аналітичний звіт",
        section_title="Знахідки",
        result_model=StructuredAnalysis,
        description="Загальні доказові знахідки Telegram-корпусу.",
    ),
    "event.v1": SchemaSpec(
        schema_id="event.v1",
        title="Таймлайн подій",
        section_title="Події",
        result_model=EventAnalysis,
        description=(
            "Події з явним статусом часу, часовою підставою, місцем "
            "і учасниками."
        ),
    ),
    "claim.v1": SchemaSpec(
        schema_id="claim.v1",
        title="Твердження та суперечності",
        section_title="Твердження",
        result_model=ClaimAnalysis,
        description=(
            "Атрибутовані перевірювані твердження зі статусом "
            "внутрішньої підтримки або суперечності."
        ),
    ),
    "task.v1": SchemaSpec(
        schema_id="task.v1",
        title="Задачі та рішення",
        section_title="Задачі",
        result_model=TaskAnalysis,
        description=(
            "Робочі задачі зі статусом, відповідальним, дедлайном, "
            "пріоритетом і очікуваним результатом."
        ),
    ),
    "insight_candidate.v1": SchemaSpec(
        schema_id="insight_candidate.v1",
        title="Кандидати в інсайти",
        section_title="Кандидати",
        result_model=InsightCandidateAnalysis,
        description=(
            "Практичні або аналітичні кандидати з контекстом, обмеженнями "
            "та багатовимірною оцінкою цінності."
        ),
    ),
    "insight.v1": SchemaSpec(
        schema_id="insight.v1",
        title="Insight Digest",
        section_title="Інсайти",
        result_model=InsightAnalysis,
        description=(
            "Синтезовані інсайти зі значущістю, альтернативними "
            "поясненнями та потребами перевірки."
        ),
    ),
    "comparison.v1": SchemaSpec(
        schema_id="comparison.v1",
        title="Порівняння findings",
        section_title="Зміни",
        result_model=ComparisonAnalysis,
        description=(
            "Детерміноване порівняння двох наборів findings: нові, "
            "зниклі, змінені та незмінні елементи."
        ),
    ),
}


def schema_spec(schema_id: str) -> SchemaSpec:
    try:
        return SCHEMA_REGISTRY[schema_id]
    except KeyError as exc:
        raise StructuredResultError(
            f"Невідома схема структурованого результату: {schema_id}"
        ) from exc


def schema_catalog() -> list[dict[str, Any]]:
    return [
        {
            "schema_id": spec.schema_id,
            "title": spec.title,
            "description": spec.description,
            "json_schema": spec.result_model.model_json_schema(),
        }
        for spec in SCHEMA_REGISTRY.values()
    ]


def response_format(
    schema_id: str = "telegram_analysis.v1",
) -> dict[str, Any]:
    spec = schema_spec(schema_id)
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema_id.replace(".", "_").replace("-", "_"),
            "strict": True,
            "schema": spec.result_model.model_json_schema(),
        },
    }


def _bounded_unique_strings(value: Any, maximum: int) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        normalized = item.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
        if len(result) >= maximum:
            break
    return result


def parse_structured_result(
    content: str,
    schema_id: str = "telegram_analysis.v1",
) -> StructuredAnalysis:
    spec = schema_spec(schema_id)
    try:
        payload = json.loads(content)
    except json.JSONDecodeError as exc:
        raise StructuredResultError(
            "Модель повернула незавершений або пошкоджений JSON. "
            "Найчастіше це означає, що відповідь уперлася в Max output tokens. "
            "Зменште корпус чи кількість очікуваних знахідок і повторіть аналіз."
        ) from exc

    if isinstance(payload, dict) and isinstance(payload.get("findings"), list):
        payload["findings"] = payload["findings"][:MAX_FINDINGS]
        for finding in payload["findings"]:
            if not isinstance(finding, dict):
                continue
            finding["source_refs"] = _bounded_unique_strings(
                finding.get("source_refs"),
                MAX_SOURCE_REFS_PER_FINDING,
            )
            finding["entities"] = _bounded_unique_strings(
                finding.get("entities"),
                MAX_ENTITIES_PER_FINDING,
            )
            finding["tags"] = _bounded_unique_strings(
                finding.get("tags"),
                MAX_TAGS_PER_FINDING,
            )
            if schema_id in {"insight.v1", "comparison.v1"}:
                finding["derived_from"] = _bounded_unique_strings(
                    finding.get("derived_from") or finding.get("source_refs"),
                    MAX_DERIVED_REFS_PER_FINDING,
                )
            if schema_id == "event.v1":
                finding["participants"] = _bounded_unique_strings(
                    finding.get("participants"),
                    MAX_ENTITIES_PER_FINDING,
                )
            if schema_id == "comparison.v1":
                finding["changed_fields"] = _bounded_unique_strings(
                    finding.get("changed_fields"),
                    32,
                )
    try:
        return spec.result_model.model_validate(payload)
    except ValidationError as exc:
        raise StructuredResultError(
            "Модель повернула JSON, який не відповідає схемі аналітичного "
            "звіту. Спробуйте повторити запит або використати іншу модель."
        ) from exc


def validate_profile_result(
    result: StructuredAnalysis,
    schema_id: str,
) -> tuple[StructuredAnalysis, dict[str, Any]]:
    """Apply deterministic semantic rules specific to the declared schema."""
    schema_spec(schema_id)
    accepted = []
    rejected: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for index, finding in enumerate(result.findings):
        key = (
            " ".join(finding.title.lower().split()),
            " ".join(finding.summary.lower().split())[:500],
        )
        if key in seen:
            rejected.append({"index": index, "reason": "duplicate_finding"})
            continue
        seen.add(key)
        finding.source_refs = list(dict.fromkeys(finding.source_refs))
        finding.entities = list(dict.fromkeys(finding.entities))
        finding.tags = list(dict.fromkeys(finding.tags))

        if schema_id in {"insight_candidate.v1", "insight.v1"}:
            finding.source_refs = finding.source_refs[:8]
            scores = getattr(finding, "scores")
            if (
                scores.usefulness < 0.2
                and scores.actionability < 0.2
                and scores.novelty < 0.2
            ):
                rejected.append(
                    {"index": index, "reason": "low_analytical_value"}
                )
                continue
            if not finding.source_refs:
                rejected.append(
                    {"index": index, "reason": "insight_without_evidence"}
                )
                continue
            if finding.evidence_type in {"inference", "speculation"}:
                if len(finding.source_refs) < 2:
                    warnings.append(
                        {
                            "index": index,
                            "reason": "weak_inference_support",
                        }
                    )
        if schema_id == "insight.v1":
            if not getattr(finding, "derived_from"):
                rejected.append(
                    {"index": index, "reason": "missing_derived_from"}
                )
                continue
            if not getattr(finding, "alternative_explanations"):
                warnings.append(
                    {"index": index, "reason": "no_alternative_explanations"}
                )
            if not getattr(finding, "verification_needs"):
                warnings.append(
                    {"index": index, "reason": "no_verification_needs"}
                )
        if schema_id == "event.v1":
            time_status = getattr(finding, "time_status")
            if time_status in {"known", "approximate"} and not finding.event_time:
                rejected.append(
                    {"index": index, "reason": "event_time_required"}
                )
                continue
            if time_status == "unknown" and finding.event_time:
                warnings.append(
                    {"index": index, "reason": "unknown_event_has_time"}
                )
        if schema_id == "claim.v1":
            claimant = getattr(finding, "claimant").strip().lower()
            if claimant in {"unknown", "невідомо", "невідомий", "невідома"}:
                warnings.append(
                    {"index": index, "reason": "unknown_claimant"}
                )
        if schema_id == "task.v1":
            if not getattr(finding, "owner"):
                warnings.append({"index": index, "reason": "owner_not_stated"})
            if not getattr(finding, "deadline"):
                warnings.append(
                    {"index": index, "reason": "deadline_not_stated"}
                )
        accepted.append(finding)

    result.findings = accepted
    return result, {
        "schema_id": schema_id,
        "accepted_finding_count": len(accepted),
        "rejected_finding_count": len(rejected),
        "warning_count": len(warnings),
        "rejections": rejected[:100],
        "warnings": warnings[:100],
    }


def validate_evidence(
    result: StructuredAnalysis,
    valid_source_refs: set[str],
) -> tuple[StructuredAnalysis, dict[str, Any]]:
    invalid_refs: list[str] = []
    cited = 0
    for finding in result.findings:
        valid = []
        for reference in finding.source_refs:
            if reference in valid_source_refs:
                valid.append(reference)
            else:
                invalid_refs.append(reference)
        finding.source_refs = list(dict.fromkeys(valid))
        if finding.source_refs:
            cited += 1
    total = len(result.findings)
    unique_invalid_refs = sorted(set(invalid_refs))
    return result, {
        "finding_count": total,
        "cited_finding_count": cited,
        "citation_coverage": cited / total if total else 1.0,
        "invalid_source_ref_count": len(unique_invalid_refs),
        "invalid_source_refs": unique_invalid_refs[:100],
    }


def render_structured_markdown(
    result: StructuredAnalysis,
    evidence_metrics: dict[str, Any],
    schema_id: str = "telegram_analysis.v1",
) -> str:
    spec = schema_spec(schema_id)
    is_insight_report = schema_id in {"insight_candidate.v1", "insight.v1"}
    lines = [
        f"# {spec.title}",
        "",
        result.overview.strip(),
        "",
        f"## {spec.section_title}",
        "",
    ]
    if not result.findings:
        lines.append(
            "_Суттєвих інсайтів не виявлено._"
            if is_insight_report
            else "_Суттєвих знахідок не виявлено._"
        )
    for index, finding in enumerate(result.findings, start=1):
        lines.extend(
            [
                f"### {index}. {finding.title}",
                "",
                finding.summary.strip(),
                "",
                f"- **Тип:** `{finding.type}`",
                f"- **Evidence type:** `{finding.evidence_type}`",
                f"- **Confidence:** {finding.confidence:.0%}",
            ]
        )
        if finding.event_time:
            lines.append(f"- **Час події:** {finding.event_time}")
        if finding.entities:
            lines.append(
                "- **Сутності:** "
                + ", ".join(f"`{item}`" for item in finding.entities)
            )
        if finding.tags:
            lines.append(
                "- **Теги:** " + ", ".join(f"`{item}`" for item in finding.tags)
            )
        if isinstance(finding, EventFinding):
            lines.append(f"- **Статус часу:** `{finding.time_status}`")
            lines.append(f"- **Підстава часу:** {finding.time_basis}")
            if finding.location:
                lines.append(f"- **Місце:** {finding.location}")
            if finding.participants:
                lines.append(
                    "- **Учасники:** "
                    + ", ".join(f"`{item}`" for item in finding.participants)
                )
        if isinstance(finding, ClaimFinding):
            lines.extend(
                [
                    f"- **Автор твердження:** {finding.claimant}",
                    f"- **Твердження:** {finding.claim}",
                    f"- **Атрибуція:** `{finding.attribution}`",
                    f"- **Статус:** `{finding.claim_status}`",
                ]
            )
        if isinstance(finding, TaskFinding):
            lines.extend(
                [
                    f"- **Статус:** `{finding.status}`",
                    f"- **Пріоритет:** `{finding.priority}`",
                    f"- **Результат:** {finding.deliverable}",
                    f"- **Відповідальний:** {finding.owner or '—'}",
                    f"- **Дедлайн:** {finding.deadline or '—'}",
                ]
            )
        if isinstance(finding, InsightCandidateFinding):
            lines.extend(
                [
                    f"- **Контекст:** {finding.context}",
                    (
                        f"- **Рекомендація:** {finding.recommendation}"
                        if finding.recommendation
                        else "- **Рекомендація:** —"
                    ),
                    (
                        f"- **Обмеження:** {finding.limitations}"
                        if finding.limitations
                        else "- **Обмеження:** —"
                    ),
                    "- **Оцінки:** "
                    f"usefulness {finding.scores.usefulness:.0%}, "
                    f"novelty {finding.scores.novelty:.0%}, "
                    f"evidence {finding.scores.evidence_strength:.0%}, "
                    f"actionability {finding.scores.actionability:.0%}",
                ]
            )
        if isinstance(finding, InsightFinding):
            lines.append(f"- **Значущість:** {finding.significance}")
            lines.append(f"- **Часовий горизонт:** `{finding.time_horizon}`")
            if finding.alternative_explanations:
                lines.append(
                    "- **Альтернативні пояснення:** "
                    + "; ".join(finding.alternative_explanations)
                )
            if finding.verification_needs:
                lines.append(
                    "- **Що перевірити:** "
                    + "; ".join(finding.verification_needs)
                )
            if finding.derived_from:
                lines.append(
                    "- **Похідні артефакти:** "
                    + ", ".join(f"`{item}`" for item in finding.derived_from)
                )
        if isinstance(finding, ComparisonFinding):
            lines.extend(
                [
                    f"- **Зміна:** `{finding.change_type}`",
                    "- **Baseline finding:** "
                    + (f"`{finding.baseline_finding_id}`" if finding.baseline_finding_id else "—"),
                    "- **Current finding:** "
                    + (f"`{finding.current_finding_id}`" if finding.current_finding_id else "—"),
                ]
            )
            if finding.changed_fields:
                lines.append(
                    "- **Змінені поля:** "
                    + ", ".join(f"`{item}`" for item in finding.changed_fields)
                )
        if finding.source_refs:
            lines.append(
                "- **Джерела:** "
                + ", ".join(f"[{reference}]" for reference in finding.source_refs)
            )
        else:
            lines.append("- **Джерела:** ⚠ немає валідного посилання")
        lines.append("")
    invalid = evidence_metrics.get("invalid_source_refs") or []
    lines.extend(
        [
            "---",
            "",
            "## Контроль доказовості",
            "",
            f"- Знахідок: {evidence_metrics.get('finding_count', 0)}",
            "- Покриття валідними джерелами: "
            f"{evidence_metrics.get('citation_coverage', 0):.0%}",
        ]
    )
    if invalid:
        invalid_count = evidence_metrics.get(
            "invalid_source_ref_count",
            len(invalid),
        )
        lines.append(
            "- Невалідні посилання, відкинуті валідатором: "
            + ", ".join(f"`{item}`" for item in invalid[:20])
            + (
                f" … і ще {invalid_count - 20}"
                if invalid_count > 20
                else ""
            )
        )
    return "\n".join(lines).strip() + "\n"
