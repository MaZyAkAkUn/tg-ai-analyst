import asyncio
import json
import re
from pathlib import Path
from uuid import uuid4

import pytest

from app.db import Database
from app.models import AnalysisInput
from app.workflow_engine import (
    WorkflowEngine,
    WorkflowValidationError,
    analysis_runtime_input,
    compile_workflow,
    simple_workflow_snapshot,
)


class FakeOpenRouter:
    model_catalog = {}

    def __init__(self):
        self.calls: list[dict] = []

    def estimate_cost(self, **_kwargs):
        return 0.012

    async def resolve_model_limits(self, *, model, requested_max_tokens):
        return {
            "available": False,
            "model": model,
            "catalog_model_id": model,
            "context_length": None,
            "max_completion_tokens": None,
            "max_input_tokens": None,
            "effective_max_tokens": requested_max_tokens,
            "requested_max_tokens": requested_max_tokens,
            "safety_margin_tokens": None,
            "clamped": False,
        }

    async def complete(self, **kwargs):
        self.calls.append(kwargs)
        assert kwargs["response_format"]["type"] == "json_schema"
        assert kwargs["require_parameters"] is True
        match = re.search(r"source_ref=(msg:\d+)", kwargs["prompt"])
        if not match:
            match = re.search(r'"source_refs":\["(msg:\d+)"', kwargs["prompt"])
        assert match
        source_ref = match.group(1)
        finding = {
            "type": "fact",
            "title": "Тестова знахідка",
            "summary": "Підтверджено повідомленням.",
            "source_refs": [source_ref],
            "entities": ["Example"],
            "event_time": None,
            "confidence": 0.9,
            "evidence_type": "explicit_fact",
            "tags": ["test"],
        }
        schema_name = kwargs["response_format"]["json_schema"]["name"]
        if schema_name in {"insight_candidate_v1", "insight_v1"}:
            finding.update(
                {
                    "context": "Тестовий контекст",
                    "recommendation": "Перевірити на практиці",
                    "limitations": "Тестові дані",
                    "scores": {
                        "usefulness": 0.8,
                        "novelty": 0.6,
                        "specificity": 0.8,
                        "evidence_strength": 0.8,
                        "actionability": 0.8,
                        "transferability": 0.7,
                        "risk_if_wrong": 0.2,
                    },
                }
            )
        if schema_name == "insight_v1":
            finding.update(
                {
                    "significance": "Висока практична цінність",
                    "alternative_explanations": ["Тестова альтернатива"],
                    "verification_needs": ["Друге джерело"],
                    "time_horizon": "short_term",
                }
            )
        return (
            json.dumps(
                {
                    "overview": "Огляд",
                    "findings": [finding],
                },
                ensure_ascii=False,
            ),
            {
                "prompt_tokens": 100,
                "completion_tokens": 50,
                "total_tokens": 150,
                "cost": 0.01,
            },
        )


def make_database() -> tuple[Database, Path]:
    path = Path.cwd() / f".test-workflow-{uuid4().hex}.sqlite3"
    database = Database(path)
    database.init()
    return database, path


def cleanup(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{path}{suffix}")
        if candidate.exists():
            candidate.unlink()


def add_import(database: Database) -> str:
    import_id = database.create_import(
        chat_input="@example",
        chat_id=123,
        chat_title="Example",
        requested_count=2,
        filters={},
    )
    database.add_messages(
        import_id,
        [
            {
                "telegram_message_id": 10,
                "chat_id": 123,
                "date": "2026-01-01T10:00:00+00:00",
                "sender_id": 7,
                "sender_name": "Alice",
                "text": "Important fact",
                "has_media": False,
            }
        ],
    )
    return import_id


def test_builtin_profiles_and_workflows_are_seeded_idempotently() -> None:
    database, path = make_database()
    try:
        database.init()
        profiles = database.list_profiles()
        workflows = database.list_workflows()
        assert len([item for item in profiles if item["is_builtin"]]) == 12
        assert len([item for item in workflows if item["is_builtin"]]) == 4
        profile = database.get_profile("builtin-profile-general-analysis")
        assert profile is not None
        assert profile["model"] == "openai/gpt-oss-120b:nitro"
        assert profile["output_mode"] == "structured"
        assert len(database.list_profile_versions(profile["id"])) == 1
        synthesizer = database.get_profile(
            "builtin-profile-insight-synthesizer"
        )
        assert synthesizer["role"] == "synthesizer"
        assert synthesizer["input_kind"] == "analysis_collection"
        assert synthesizer["output_schema_id"] == "insight.v1"
        assert database.get_profile(
            "builtin-profile-event-timeline"
        )["output_schema_id"] == "event.v1"
        assert database.get_profile(
            "builtin-profile-claims-contradictions"
        )["output_schema_id"] == "claim.v1"
        assert database.get_profile(
            "builtin-profile-tasks-decisions"
        )["output_schema_id"] == "task.v1"
        insight_profile = database.get_profile(
            "builtin-profile-insight-practical"
        )
        assert insight_profile["options"]["include_text"] is True
        assert insight_profile["options"]["include_sender"] is False
        assert insight_profile["options"]["include_date"] is False
        assert insight_profile["options"]["include_reply_context"] is False
        assert not database.update_profile(profile["id"], profile)
        duplicate_id = database.duplicate_profile(profile["id"], name="Моя копія")
        assert duplicate_id is not None
        assert not database.get_profile(duplicate_id)["is_builtin"]

        current_version = database.get_profile_version(
            profile_id=profile["id"]
        )
        old_definition = current_version["definition"]
        old_definition["generation"]["model"] = "google/gemini-2.5-flash"
        with database.connect() as connection:
            connection.execute(
                "UPDATE analysis_profiles SET model = ? WHERE id = ?",
                ("google/gemini-2.5-flash", profile["id"]),
            )
            connection.execute(
                """
                UPDATE analysis_profile_versions
                SET definition_json = ?
                WHERE id = ?
                """,
                (
                    json.dumps(old_definition, ensure_ascii=False),
                    current_version["id"],
                ),
            )
        database.init()
        migrated = database.get_profile(profile["id"])
        assert migrated["model"] == "openai/gpt-oss-120b:nitro"
        assert len(database.list_profile_versions(profile["id"])) == 2
    finally:
        cleanup(path)


def test_compiler_rejects_cycles_and_incompatible_ports() -> None:
    valid = simple_workflow_snapshot("builtin-profile-general-analysis")
    assert compile_workflow(valid) == ["source", "analyze", "verify", "report"]

    invalid = simple_workflow_snapshot("builtin-profile-general-analysis")
    invalid["edges"][0]["target_port"] = "analyses"
    with pytest.raises(WorkflowValidationError, match="input port"):
        compile_workflow(invalid)

    cyclic = simple_workflow_snapshot("builtin-profile-general-analysis")
    cyclic["edges"].append(
        {
            "id": "report-analyze",
            "source_node": "report",
            "source_port": "report",
            "target_node": "analyze",
            "target_port": "messages",
        }
    )
    with pytest.raises(WorkflowValidationError):
        compile_workflow(cyclic)


def test_compiler_supports_parallel_analysis_branches_with_merge() -> None:
    definition = {
        "schema_version": 1,
        "nodes": [
            {"id": "source", "type": "telegram_source", "config": {}},
            {
                "id": "events",
                "type": "analysis_profile",
                "config": {"profile_id": "builtin-profile-event-timeline"},
            },
            {
                "id": "claims",
                "type": "analysis_profile",
                "config": {
                    "profile_id": "builtin-profile-claims-contradictions"
                },
            },
            {"id": "merge", "type": "merge_findings", "config": {}},
            {"id": "verify", "type": "verify_evidence", "config": {}},
            {"id": "report", "type": "render_report", "config": {}},
        ],
        "edges": [
            {
                "source_node": "source",
                "source_port": "messages",
                "target_node": "events",
                "target_port": "messages",
            },
            {
                "source_node": "source",
                "source_port": "messages",
                "target_node": "claims",
                "target_port": "messages",
            },
            {
                "source_node": "events",
                "source_port": "analyses",
                "target_node": "merge",
                "target_port": "analyses",
            },
            {
                "source_node": "claims",
                "source_port": "analyses",
                "target_node": "merge",
                "target_port": "analyses",
            },
            {
                "source_node": "merge",
                "source_port": "analyses",
                "target_node": "verify",
                "target_port": "analyses",
            },
            {
                "source_node": "verify",
                "source_port": "analyses",
                "target_node": "report",
                "target_port": "analyses",
            },
        ],
    }
    order = compile_workflow(definition)
    assert order[0] == "source"
    assert order.index("merge") > order.index("events")
    assert order.index("merge") > order.index("claims")
    assert order[-1] == "report"


def test_insight_miner_compiles_and_synthesizes_parallel_findings() -> None:
    database, path = make_database()
    try:
        import_id = add_import(database)
        workflow = database.get_workflow("builtin-workflow-insight-miner-v1")
        assert workflow is not None
        order = compile_workflow(workflow["definition"])
        assert order[0] == "source"
        assert order.index("merge") > order.index("practical")
        assert order.index("synthesize") > order.index("merge")
        assert order[-1] == "report"

        definition = workflow["definition"]
        for node in definition["nodes"]:
            if node["type"] not in {"analysis_profile", "synthesis_profile"}:
                continue
            profile = database.get_profile(node["config"]["profile_id"])
            node["config"]["profile_version_id"] = profile["current_version_id"]

        fake = FakeOpenRouter()
        run_id = database.create_workflow_run(
            workflow_version_id=workflow["current_version_id"],
            import_id=import_id,
            definition_snapshot=definition,
            input_payload={
                "import_id": import_id,
                "message_count": 100,
                "limit_messages": True,
                "limit_chars": True,
                "max_input_chars": 120_000,
                "reuse_cache": False,
            },
            estimated_tokens=100,
        )
        result = asyncio.run(WorkflowEngine(database, fake).execute(run_id))
        run = database.get_workflow_run(run_id)
        assert run["status"] == "completed"
        assert len(run["nodes"]) == 8
        assert len(fake.calls) == 4
        assert result["structured_result"]["results"][0]["findings"]
        assert result["usage"]["total_tokens"] == 600
        synthesis_node = next(
            node for node in run["nodes"] if node["node_id"] == "synthesize"
        )
        artifact = database.get_artifact(
            synthesis_node["output_artifact_ids"][0]
        )
        assert artifact["payload"]["items"][0]["schema_id"] == "insight.v1"
        assert len(artifact["payload"]["items"][0]["derived_from"]) == 3
        findings, total = database.list_intelligence_findings(
            schema_id="insight.v1"
        )
        assert total == 1
        assert findings[0]["details"]["scores"]["usefulness"] == 0.8
        sources = database.intelligence_finding_sources(findings[0]["id"])
        assert sources and sources[0]["text"] == "Important fact"
    finally:
        cleanup(path)


def test_simple_analysis_runs_as_typed_workflow_and_reuses_cache() -> None:
    database, path = make_database()
    try:
        import_id = add_import(database)
        database.add_messages(
            import_id,
            [
                {
                    "telegram_message_id": 11,
                    "chat_id": 123,
                    "date": "2026-01-01T11:00:00+00:00",
                    "sender_id": 8,
                    "sender_name": "Bob",
                    "text": "Second important fact",
                    "has_media": False,
                }
            ],
        )
        template = database.get_workflow("builtin-workflow-general-analysis")
        payload = AnalysisInput(
            import_id=import_id,
            profile_id="builtin-profile-general-analysis",
            model="test/model",
            system_prompt="System",
            instruction="Analyze",
            limit_messages=False,
            message_count=1,
            limit_chars=False,
            max_input_chars=10_000,
            max_tokens=500,
        )
        snapshot = simple_workflow_snapshot(payload.profile_id)
        engine = WorkflowEngine(database, FakeOpenRouter())

        run_id = database.create_workflow_run(
            workflow_version_id=template["current_version_id"],
            import_id=import_id,
            definition_snapshot=snapshot,
            input_payload=analysis_runtime_input(payload),
            estimated_tokens=100,
        )
        result = asyncio.run(engine.execute(run_id))
        run = database.get_workflow_run(run_id)
        assert run["status"] == "completed"
        assert len(run["nodes"]) == 4
        assert result["included_count"] == 2
        assert not result["truncated"]
        assert result["structured_result"]["results"][0]["findings"][0][
            "source_refs"
        ]
        assert result["evidence_metrics"]["citation_coverage"] == 1
        assert "Контроль доказовості" in result["result"]
        findings, total = database.list_intelligence_findings(
            import_id=import_id,
            schema_id="telegram_analysis.v1",
        )
        assert total == 1
        assert findings[0]["source_refs"]

        second_run_id = database.create_workflow_run(
            workflow_version_id=template["current_version_id"],
            import_id=import_id,
            definition_snapshot=snapshot,
            input_payload=analysis_runtime_input(payload),
            estimated_tokens=100,
        )
        asyncio.run(engine.execute(second_run_id))
        second = database.get_workflow_run(second_run_id)
        assert all(node["cache_hit"] for node in second["nodes"])
        assert second["actual_cost"] == 0
    finally:
        cleanup(path)


def test_previous_results_can_be_compared_without_llm_calls() -> None:
    database, path = make_database()
    try:
        import_id = add_import(database)

        def stored_analysis(title: str, findings: list[dict]) -> str:
            structured_result = {
                "results": [
                    {
                        "schema_id": "telegram_analysis.v1",
                        "overview": title,
                        "findings": findings,
                    }
                ]
            }
            analysis_id = database.create_analysis(
                import_id=import_id,
                profile_id=None,
                model="test/model",
                system_prompt="",
                instruction=title,
                options={},
                message_count=1,
                request_chars=0,
                included_count=1,
                truncated=False,
                result=title,
                usage=None,
                structured_result=structured_result,
            )
            database.replace_intelligence_findings(
                analysis_id=analysis_id,
                workflow_run_id=None,
                import_id=import_id,
                profile_id=None,
                profile_version_id=None,
                structured_result=structured_result,
            )
            return analysis_id

        common = {
            "type": "fact",
            "source_refs": ["msg:1"],
            "entities": [],
            "event_time": None,
            "confidence": 0.8,
            "evidence_type": "reported_claim",
            "tags": [],
        }
        baseline_id = stored_analysis(
            "Baseline",
            [
                {
                    **common,
                    "title": "Shared",
                    "summary": "Old summary",
                },
                {
                    **common,
                    "title": "Removed",
                    "summary": "Will disappear",
                },
            ],
        )
        current_id = stored_analysis(
            "Current",
            [
                {
                    **common,
                    "title": "Shared",
                    "summary": "New summary",
                },
                {
                    **common,
                    "title": "Added",
                    "summary": "New finding",
                },
            ],
        )
        definition = {
            "schema_version": 1,
            "nodes": [
                {
                    "id": "baseline",
                    "type": "previous_result_source",
                    "config": {"analysis_id": baseline_id},
                },
                {
                    "id": "current",
                    "type": "previous_result_source",
                    "config": {"analysis_id": current_id},
                },
                {
                    "id": "compare",
                    "type": "compare_findings",
                    "config": {
                        "baseline_node_id": "baseline",
                        "current_node_id": "current",
                    },
                },
                {"id": "verify", "type": "verify_evidence", "config": {}},
                {"id": "report", "type": "render_report", "config": {}},
            ],
            "edges": [
                {
                    "source_node": "baseline",
                    "source_port": "analyses",
                    "target_node": "compare",
                    "target_port": "analyses",
                },
                {
                    "source_node": "current",
                    "source_port": "analyses",
                    "target_node": "compare",
                    "target_port": "analyses",
                },
                {
                    "source_node": "compare",
                    "source_port": "analyses",
                    "target_node": "verify",
                    "target_port": "analyses",
                },
                {
                    "source_node": "verify",
                    "source_port": "analyses",
                    "target_node": "report",
                    "target_port": "analyses",
                },
            ],
        }
        assert compile_workflow(definition)[-1] == "report"
        template = database.get_workflow("builtin-workflow-general-analysis")
        fake = FakeOpenRouter()
        run_id = database.create_workflow_run(
            workflow_version_id=template["current_version_id"],
            import_id=import_id,
            definition_snapshot=definition,
            input_payload={
                "import_id": import_id,
                "reuse_cache": False,
            },
            estimated_tokens=0,
        )
        result = asyncio.run(WorkflowEngine(database, fake).execute(run_id))
        findings = result["structured_result"]["results"][0]["findings"]
        assert {item["change_type"] for item in findings} == {
            "added",
            "removed",
            "changed",
        }
        assert not fake.calls
        stored, total = database.list_intelligence_findings(
            analysis_id=result["id"],
            schema_id="comparison.v1",
        )
        assert total == 3
        assert all(item["details"]["derived_from"] for item in stored)
    finally:
        cleanup(path)


def test_node_specific_limits_and_generation_overrides_affect_runtime() -> None:
    database, path = make_database()
    try:
        import_id = add_import(database)
        database.add_messages(
            import_id,
            [
                {
                    "telegram_message_id": 11,
                    "chat_id": 123,
                    "date": "2026-01-01T11:00:00+00:00",
                    "sender_id": 8,
                    "sender_name": "Bob",
                    "text": "Newest fact",
                    "has_media": False,
                }
            ],
        )
        template = database.get_workflow("builtin-workflow-general-analysis")
        snapshot = simple_workflow_snapshot("builtin-profile-general-analysis")
        snapshot["nodes"][0]["config"] = {
            "limit_messages": True,
            "message_count": 1,
        }
        snapshot["nodes"][1]["config"].update(
            {
                "temperature": 0.15,
                "max_tokens": 321,
                "limit_messages": True,
                "message_count": 1,
            }
        )
        assert compile_workflow(snapshot) == [
            "source",
            "analyze",
            "verify",
            "report",
        ]

        payload = AnalysisInput(
            import_id=import_id,
            profile_id="builtin-profile-general-analysis",
            model="test/model",
            system_prompt="System",
            instruction="Analyze",
            limit_messages=False,
            limit_chars=False,
            max_tokens=500,
        )
        fake_openrouter = FakeOpenRouter()
        engine = WorkflowEngine(database, fake_openrouter)
        run_id = database.create_workflow_run(
            workflow_version_id=template["current_version_id"],
            import_id=import_id,
            definition_snapshot=snapshot,
            input_payload=analysis_runtime_input(payload),
            estimated_tokens=100,
        )
        result = asyncio.run(engine.execute(run_id))
        assert result["included_count"] == 1
        assert result["truncated"]
        assert fake_openrouter.calls[0]["temperature"] == 0.15
        assert fake_openrouter.calls[0]["max_tokens"] == 321

        invalid = json.loads(json.dumps(snapshot))
        invalid["nodes"][1]["config"]["temperature"] = 2.5
        with pytest.raises(WorkflowValidationError, match="Невалідні параметри"):
            compile_workflow(invalid)
    finally:
        cleanup(path)


def test_materialized_profile_contract_and_context_overrides_run() -> None:
    database, path = make_database()
    try:
        import_id = add_import(database)
        template = database.get_workflow("builtin-workflow-general-analysis")
        profile = database.get_profile("builtin-profile-osint-signals")
        snapshot = simple_workflow_snapshot(profile["id"])
        snapshot["nodes"][1]["config"].update(
            {
                "profile_version_id": profile["current_version_id"],
                "profile_contract": {
                    "role": profile["role"],
                    "input_kind": profile["input_kind"],
                    "output_kind": profile["output_kind"],
                    "output_schema_id": profile["output_schema_id"],
                },
                "context_options": {
                    "include_text": True,
                    "include_sender": False,
                    "include_date": False,
                    "include_message_id": False,
                    "include_engagement": False,
                    "include_reply_context": False,
                    "include_media_type": False,
                },
            }
        )
        assert compile_workflow(snapshot) == [
            "source",
            "analyze",
            "verify",
            "report",
        ]

        payload = AnalysisInput(
            import_id=import_id,
            profile_id=profile["id"],
            model="test/model",
            system_prompt="System",
            instruction="Analyze OSINT signals",
            limit_messages=False,
            limit_chars=False,
            max_tokens=500,
        )
        fake_openrouter = FakeOpenRouter()
        run_id = database.create_workflow_run(
            workflow_version_id=template["current_version_id"],
            import_id=import_id,
            definition_snapshot=snapshot,
            input_payload=analysis_runtime_input(payload),
            estimated_tokens=100,
        )
        result = asyncio.run(
            WorkflowEngine(database, fake_openrouter).execute(run_id)
        )
        assert database.get_workflow_run(run_id)["status"] == "completed"
        assert result["structured_result"]["results"][0]["findings"]
        prompt = fake_openrouter.calls[0]["prompt"]
        assert "Important fact" in prompt
        assert "source_ref=msg:" in prompt
        assert "sender=" not in prompt
        assert "date=" not in prompt
    finally:
        cleanup(path)
