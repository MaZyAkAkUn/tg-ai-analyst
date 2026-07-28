import json

import pytest

from app.markdown_rendering import render_markdown
from app.reporting import export_analysis
from app.structured_results import (
    MAX_SOURCE_REFS_PER_FINDING,
    StructuredResultError,
    parse_structured_result,
    schema_catalog,
    validate_profile_result,
)
from app.token_estimation import ESTIMATION_ENCODING, estimate_tokens


def test_markdown_renderer_supports_tables_and_escapes_raw_html() -> None:
    html = render_markdown(
        "| Fact | Value |\n|---|---|\n| A | **bold** |\n\n<script>alert(1)</script>"
    )
    assert "<table>" in html
    assert "<strong>bold</strong>" in html
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_token_estimate_uses_declared_encoding() -> None:
    assert ESTIMATION_ENCODING == "o200k_base"
    assert estimate_tokens("Привіт", "Telegram report") > 0


def test_structured_result_caps_repeated_source_refs() -> None:
    result = parse_structured_result(
        json.dumps(
            {
                "overview": "Overview",
                "findings": [
                    {
                        "type": "fact",
                        "title": "Finding",
                        "summary": "Summary",
                        "source_refs": [
                            *[f"msg:{index}" for index in range(100)],
                            "msg:1",
                        ],
                        "entities": [],
                        "event_time": None,
                        "confidence": 0.9,
                        "evidence_type": "explicit_fact",
                        "tags": [],
                    }
                ],
            }
        )
    )
    assert len(result.findings[0].source_refs) == MAX_SOURCE_REFS_PER_FINDING
    assert result.findings[0].source_refs[0] == "msg:0"


def test_structured_result_reports_truncated_json_cleanly() -> None:
    with pytest.raises(StructuredResultError) as error:
        parse_structured_result('{"overview":"ok","findings":[{"summary":"unterminated')

    assert "незавершений" in str(error.value)
    assert "Max output tokens" in str(error.value)


def test_schema_registry_has_distinct_executable_contracts() -> None:
    catalog = {
        item["schema_id"]: item
        for item in schema_catalog()
    }

    assert set(catalog) == {
        "telegram_analysis.v1",
        "event.v1",
        "claim.v1",
        "task.v1",
        "insight_candidate.v1",
        "insight.v1",
        "comparison.v1",
    }
    candidate_schema = json.dumps(
        catalog["insight_candidate.v1"]["json_schema"]
    )
    final_schema = json.dumps(catalog["insight.v1"]["json_schema"])
    assert "scores" in candidate_schema
    assert "significance" in final_schema
    assert "verification_needs" in final_schema
    assert "time_status" in json.dumps(catalog["event.v1"]["json_schema"])
    assert "claimant" in json.dumps(catalog["claim.v1"]["json_schema"])
    assert "owner" in json.dumps(catalog["task.v1"]["json_schema"])
    assert "change_type" in json.dumps(catalog["comparison.v1"]["json_schema"])


def test_profile_specific_event_claim_and_task_contracts() -> None:
    common = {
        "type": "test",
        "title": "Typed finding",
        "summary": "Typed summary",
        "source_refs": ["msg:1"],
        "entities": [],
        "event_time": None,
        "confidence": 0.8,
        "evidence_type": "reported_claim",
        "tags": [],
    }
    event = parse_structured_result(
        json.dumps(
            {
                "overview": "Events",
                "findings": [
                    {
                        **common,
                        "time_status": "known",
                        "time_basis": "У повідомленні вказано дату",
                        "location": None,
                        "participants": [],
                    }
                ],
            }
        ),
        "event.v1",
    )
    event, event_metrics = validate_profile_result(event, "event.v1")
    assert not event.findings
    assert event_metrics["rejections"][0]["reason"] == "event_time_required"

    claim = parse_structured_result(
        json.dumps(
            {
                "overview": "Claims",
                "findings": [
                    {
                        **common,
                        "claimant": "Alice",
                        "claim": "Сервіс готовий",
                        "attribution": "direct",
                        "claim_status": "unverified",
                    }
                ],
            }
        ),
        "claim.v1",
    )
    claim, claim_metrics = validate_profile_result(claim, "claim.v1")
    assert claim.findings[0].claimant == "Alice"
    assert claim_metrics["warning_count"] == 0

    task = parse_structured_result(
        json.dumps(
            {
                "overview": "Tasks",
                "findings": [
                    {
                        **common,
                        "owner": None,
                        "deadline": None,
                        "status": "open",
                        "priority": "unknown",
                        "deliverable": "Підготувати звіт",
                    }
                ],
            }
        ),
        "task.v1",
    )
    task, task_metrics = validate_profile_result(task, "task.v1")
    assert task.findings[0].status == "open"
    assert {item["reason"] for item in task_metrics["warnings"]} == {
        "owner_not_stated",
        "deadline_not_stated",
    }


def test_insight_validator_deduplicates_and_rejects_low_value() -> None:
    base = {
        "type": "workaround",
        "title": "Корисний обхід",
        "summary": "Конкретний перевірений обхід проблеми.",
        "source_refs": ["msg:1", "msg:1"],
        "entities": [],
        "event_time": None,
        "confidence": 0.8,
        "evidence_type": "reported_claim",
        "tags": ["workaround"],
        "context": "Технічний чат",
        "recommendation": "Застосувати після перевірки",
        "limitations": "Одна версія клієнта",
        "scores": {
            "usefulness": 0.8,
            "novelty": 0.6,
            "specificity": 0.8,
            "evidence_strength": 0.7,
            "actionability": 0.9,
            "transferability": 0.6,
            "risk_if_wrong": 0.2,
        },
    }
    result = parse_structured_result(
        json.dumps(
            {
                "overview": "Overview",
                "findings": [
                    base,
                    base,
                    {
                        **base,
                        "title": "Низькоцінний кандидат",
                        "scores": {
                            **base["scores"],
                            "usefulness": 0.1,
                            "novelty": 0.1,
                            "actionability": 0.1,
                        },
                    },
                ],
            }
        ),
        "insight_candidate.v1",
    )

    result, metrics = validate_profile_result(
        result,
        "insight_candidate.v1",
    )

    assert len(result.findings) == 1
    assert result.findings[0].source_refs == ["msg:1"]
    assert metrics["rejected_finding_count"] == 2


def test_analysis_report_exports_markdown_html_and_json() -> None:
    analysis = {
        "id": "analysis",
        "import_id": "import",
        "profile_id": None,
        "model": "openai/test",
        "system_prompt": "System",
        "instruction": "Summarize",
        "options": {},
        "message_count": 20,
        "request_chars": 100,
        "included_count": 20,
        "truncated": False,
        "result": "## Result\n\n| A | B |\n|---|---|\n| 1 | 2 |",
        "usage": {"total_tokens": 50},
        "created_at": "2026-07-28T10:00:00+00:00",
    }
    import_info = {
        "chat_title": "Тест",
        "chat_id": 1,
    }

    markdown, markdown_type, markdown_name = export_analysis(
        analysis, import_info, "md"
    )
    html, html_type, html_name = export_analysis(analysis, import_info, "html")
    json_content, json_type, json_name = export_analysis(
        analysis, import_info, "json"
    )

    assert b"## Result" in markdown
    assert markdown_type.startswith("text/markdown")
    assert markdown_name.endswith(".md")
    assert b"<table>" in html
    assert html_type.startswith("text/html")
    assert html_name.endswith(".html")
    assert b'"analysis"' in json_content
    assert json_type.startswith("application/json")
    assert json_name.endswith(".json")
