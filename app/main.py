from __future__ import annotations

import asyncio
import sqlite3
from copy import deepcopy
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.db import Database
from app.exporting import export_messages
from app.markdown_rendering import render_markdown
from app.models import (
    AnalysisInput,
    AnalysisProfileInput,
    ImportInput,
    ProjectInput,
    RuntimeConfigInput,
    TwoFactorInput,
    WorkflowDefinitionInput,
    WorkflowInput,
    WorkflowRunInput,
)
from app.openrouter_service import OpenRouterError, OpenRouterService
from app.prompting import build_analysis_prompt
from app.reporting import export_analysis
from app.structured_results import schema_catalog, schema_spec
from app.telegram_service import TelegramService
from app.token_estimation import estimate_tokens, estimation_method
from app.workflow_engine import (
    WorkflowEngine,
    WorkflowValidationError,
    analysis_runtime_input,
    compile_workflow,
    node_catalog,
    simple_workflow_snapshot,
)


db = Database(settings.database_path)
telegram = TelegramService(
    settings.telegram_session_path,
    settings.telegram_api_id,
    settings.telegram_api_hash,
)
openrouter = OpenRouterService(
    settings.openrouter_base_url,
    settings.openrouter_api_key,
    trust_env=settings.openrouter_trust_env,
)
runtime_default_model = settings.openrouter_default_model
workflow_engine = WorkflowEngine(db, openrouter)
background_workflow_tasks: set[asyncio.Task[Any]] = set()


async def hydrate_persisted_settings() -> None:
    global runtime_default_model
    persisted = db.get_settings()
    api_id = persisted.get("telegram_api_id")
    api_hash = persisted.get("telegram_api_hash")
    if api_id and api_hash:
        await telegram.configure(int(api_id), api_hash)
    if persisted.get("openrouter_api_key"):
        openrouter.configure(persisted["openrouter_api_key"])
    if persisted.get("default_model"):
        runtime_default_model = persisted["default_model"]


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    await hydrate_persisted_settings()
    yield
    if telegram.client and telegram.client.is_connected():
        await telegram.client.disconnect()


app = FastAPI(
    title="TG AI Analyst",
    description="Local Telegram import and OpenRouter analysis workspace",
    version="0.3.0",
    lifespan=lifespan,
)


def api_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, OpenRouterError):
        return HTTPException(status_code=exc.status_code, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


def attachment_headers(filename: str) -> dict[str, str]:
    return {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
    }


def serialize_analysis(item: dict[str, Any]) -> dict[str, Any]:
    result = dict(item)
    result["result_html"] = render_markdown(result["result"])
    import_info = db.get_import(result["import_id"])
    result["import_title"] = (
        import_info["chat_title"] if import_info else "Telegram import"
    )
    return result


def active_project_id() -> str:
    return db.get_active_project_id()


async def model_limits_for(
    model: str,
    requested_max_tokens: int,
) -> dict[str, Any]:
    try:
        return await openrouter.resolve_model_limits(
            model=model,
            requested_max_tokens=requested_max_tokens,
        )
    except OpenRouterError as exc:
        return {
            "available": False,
            "model": model,
            "catalog_model_id": None,
            "context_length": None,
            "max_completion_tokens": None,
            "max_input_tokens": None,
            "effective_max_tokens": requested_max_tokens,
            "requested_max_tokens": requested_max_tokens,
            "safety_margin_tokens": None,
            "clamped": False,
            "warning": str(exc),
        }


async def prepare_analysis(payload: AnalysisInput) -> dict[str, Any]:
    import_info = db.get_import(payload.import_id)
    if not import_info:
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    if payload.profile_id and not db.get_profile(payload.profile_id):
        raise HTTPException(status_code=404, detail="Профіль аналізу не знайдено")
    messages, available_count = db.messages_for_analysis(
        payload.import_id,
        count=payload.message_count if payload.limit_messages else 10_000,
        ids=payload.message_ids,
    )
    if not messages:
        raise HTTPException(
            status_code=400,
            detail="Немає повідомлень для аналізу",
        )
    model_limits = await model_limits_for(payload.model, payload.max_tokens)
    total_input_budget = model_limits.get("max_input_tokens")
    prompt_token_budget = (
        max(0, int(total_input_budget) - estimate_tokens(payload.system_prompt))
        if total_input_budget is not None
        else None
    )
    prompt, included_count, corpus_truncated = build_analysis_prompt(
        instruction=payload.instruction,
        messages=messages,
        options=payload.options,
        max_chars=payload.max_input_chars if payload.limit_chars else None,
        max_tokens=prompt_token_budget,
    )
    if not included_count:
        raise HTTPException(
            status_code=422,
            detail=(
                "Промпти не залишають місця для повідомлень у контекстному "
                "вікні моделі. Зменште Max output tokens або скоротіть промпти."
            ),
        )
    truncated = corpus_truncated or (
        payload.limit_messages and len(messages) < available_count
    )
    return {
        "import": import_info,
        "prompt": prompt,
        "candidate_count": len(messages),
        "available_count": available_count,
        "included_count": included_count,
        "truncated": truncated,
        "request_chars": len(payload.system_prompt) + len(prompt),
        "estimated_tokens": estimate_tokens(payload.system_prompt, prompt),
        "encoding": estimation_method(),
        "model_limits": model_limits,
        "effective_max_tokens": model_limits["effective_max_tokens"],
    }


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/config")
async def get_config() -> dict[str, Any]:
    return {
        "telegram_configured": telegram.configured,
        "openrouter_configured": bool(openrouter.api_key),
        "default_model": runtime_default_model,
        "data_dir": str(settings.app_data_dir.resolve()),
        "persistent": True,
    }


@app.post("/api/config")
async def configure(payload: RuntimeConfigInput) -> dict[str, Any]:
    global runtime_default_model
    try:
        values_to_persist: dict[str, str | int | None] = {}
        if payload.telegram_api_id is not None or payload.telegram_api_hash is not None:
            if not payload.telegram_api_id or not payload.telegram_api_hash:
                raise ValueError("Для Telegram потрібні і API ID, і API hash")
            await telegram.configure(
                payload.telegram_api_id,
                payload.telegram_api_hash,
            )
            values_to_persist.update(
                {
                    "telegram_api_id": payload.telegram_api_id,
                    "telegram_api_hash": payload.telegram_api_hash,
                }
            )
        if payload.openrouter_api_key:
            openrouter.configure(payload.openrouter_api_key)
            values_to_persist["openrouter_api_key"] = payload.openrouter_api_key
        if payload.default_model:
            runtime_default_model = payload.default_model.strip()
            values_to_persist["default_model"] = runtime_default_model
        db.save_settings(values_to_persist)
        return await get_config()
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/telegram/status")
async def telegram_status() -> dict[str, Any]:
    return await telegram.status()


@app.post("/api/telegram/qr")
async def telegram_qr() -> dict[str, Any]:
    try:
        return await telegram.start_qr_login()
    except Exception as exc:
        raise api_error(exc) from exc


@app.post("/api/telegram/2fa")
async def telegram_two_factor(payload: TwoFactorInput) -> dict[str, Any]:
    try:
        return await telegram.submit_password(payload.password)
    except Exception as exc:
        raise api_error(exc) from exc


@app.post("/api/telegram/logout")
async def telegram_logout() -> dict[str, bool]:
    try:
        await telegram.logout()
        return {"ok": True}
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/telegram/dialogs")
async def dialogs(
    q: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict[str, Any]]:
    try:
        return await telegram.list_dialogs(q, limit)
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/projects")
async def list_projects() -> dict[str, Any]:
    return {
        "items": db.list_projects(),
        "active_project_id": active_project_id(),
    }


@app.post("/api/projects")
async def create_project(payload: ProjectInput) -> dict[str, Any]:
    try:
        project_id = db.create_project(
            name=payload.name,
            description=payload.description,
            color=payload.color,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Проєкт із такою назвою вже існує",
        ) from exc
    db.set_active_project(project_id)
    project = db.get_project(project_id)
    assert project is not None
    return project


@app.put("/api/projects/{project_id}")
async def update_project(
    project_id: str,
    payload: ProjectInput,
) -> dict[str, Any]:
    try:
        updated = db.update_project(
            project_id,
            name=payload.name,
            description=payload.description,
            color=payload.color,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Проєкт із такою назвою вже існує",
        ) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Проєкт не знайдено")
    project = db.get_project(project_id)
    assert project is not None
    return project


@app.post("/api/projects/{project_id}/activate")
async def activate_project(project_id: str) -> dict[str, Any]:
    if not db.set_active_project(project_id):
        raise HTTPException(status_code=404, detail="Проєкт не знайдено")
    project = db.get_project(project_id)
    assert project is not None
    return project


@app.delete("/api/projects/{project_id}")
async def archive_project(project_id: str) -> dict[str, bool]:
    if not db.archive_project(project_id):
        raise HTTPException(
            status_code=409,
            detail="Default-проєкт не можна архівувати або проєкт не знайдено",
        )
    return {"ok": True}


@app.post("/api/imports")
async def create_import(payload: ImportInput) -> dict[str, Any]:
    try:
        chat, messages = await telegram.import_messages(payload)
        import_id = db.create_import(
            chat_input=payload.chat,
            chat_id=chat["id"],
            chat_title=chat["title"],
            chat_username=chat.get("username"),
            chat_kind=chat.get("kind"),
            avatar_data_url=chat.get("avatar_data_url"),
            requested_count=payload.count,
            filters={
                "sender": payload.sender,
                "date_from": (
                    payload.date_from.isoformat() if payload.date_from else None
                ),
                "date_to": payload.date_to.isoformat() if payload.date_to else None,
            },
        )
        db.add_messages(import_id, messages)
        item = db.get_import(import_id)
        assert item is not None
        return item
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/imports")
async def list_imports() -> list[dict[str, Any]]:
    return db.list_imports()


@app.post("/api/imports/{import_id}/refresh-identity")
async def refresh_import_identity(import_id: str) -> dict[str, Any]:
    item = db.get_import(import_id)
    if not item:
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    try:
        identity = await telegram.chat_identity(item["chat_input"])
        db.update_import_identity(
            import_id,
            chat_title=identity["title"],
            chat_username=identity.get("username"),
            chat_kind=identity.get("kind"),
            avatar_data_url=identity.get("avatar_data_url"),
        )
        updated = db.get_import(import_id)
        assert updated is not None
        return updated
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/imports/{import_id}")
async def get_import(import_id: str) -> dict[str, Any]:
    item = db.get_import(import_id)
    if not item:
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    return item


@app.delete("/api/imports/{import_id}")
async def delete_import(import_id: str) -> dict[str, bool]:
    if not db.delete_import(import_id):
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    return {"ok": True}


@app.get("/api/imports/{import_id}/messages")
async def list_messages(
    import_id: str,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    search: str | None = None,
    sender_id: int | None = None,
) -> dict[str, Any]:
    if not db.get_import(import_id):
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    messages, total = db.list_messages(
        import_id,
        limit=limit,
        offset=offset,
        search=search,
        sender_id=sender_id,
    )
    return {
        "items": messages,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/imports/{import_id}/export")
async def download_export(import_id: str, format: str = "json") -> Response:
    item = db.get_import(import_id)
    if not item:
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    try:
        content, media_type, filename = export_messages(
            item,
            db.all_messages(import_id),
            format,
        )
    except Exception as exc:
        raise api_error(exc) from exc
    return Response(
        content,
        media_type=media_type,
        headers=attachment_headers(filename),
    )


@app.get("/api/openrouter/models")
async def openrouter_models() -> list[dict[str, Any]]:
    try:
        return await openrouter.models()
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/openrouter/model-limits")
async def openrouter_model_limits(
    model: str = Query(min_length=1, max_length=200),
    max_tokens: int = Query(default=2_000, ge=64, le=1_000_000),
) -> dict[str, Any]:
    return await model_limits_for(model, max_tokens)


@app.get("/api/analysis-profiles")
async def list_analysis_profiles(
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    return db.list_profiles(include_archived=include_archived)


@app.get("/api/analysis-schemas")
async def list_analysis_schemas() -> list[dict[str, Any]]:
    return schema_catalog()


@app.post("/api/analysis-profiles")
async def create_analysis_profile(
    payload: AnalysisProfileInput,
) -> dict[str, Any]:
    try:
        schema_spec(payload.output_schema_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        profile_id = db.create_profile(payload.model_dump())
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Профіль із такою назвою вже існує",
        ) from exc
    profile = db.get_profile(profile_id)
    assert profile is not None
    return profile


@app.put("/api/analysis-profiles/{profile_id}")
async def update_analysis_profile(
    profile_id: str,
    payload: AnalysisProfileInput,
) -> dict[str, Any]:
    try:
        schema_spec(payload.output_schema_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    current = db.get_profile(profile_id)
    if current and current["is_builtin"]:
        raise HTTPException(
            status_code=409,
            detail="Вбудований профіль не редагується; створіть копію",
        )
    try:
        updated = db.update_profile(profile_id, payload.model_dump())
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Профіль із такою назвою вже існує",
        ) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Профіль не знайдено")
    profile = db.get_profile(profile_id)
    assert profile is not None
    return profile


@app.delete("/api/analysis-profiles/{profile_id}")
async def delete_analysis_profile(profile_id: str) -> dict[str, bool]:
    current = db.get_profile(profile_id)
    if current and current["is_builtin"]:
        raise HTTPException(
            status_code=409,
            detail="Вбудований профіль не можна архівувати",
        )
    if not db.delete_profile(profile_id):
        raise HTTPException(status_code=404, detail="Профіль не знайдено")
    return {"ok": True}


@app.post("/api/analysis-profiles/{profile_id}/duplicate")
async def duplicate_analysis_profile(
    profile_id: str,
    name: str | None = None,
) -> dict[str, Any]:
    try:
        duplicate_id = db.duplicate_profile(profile_id, name=name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Профіль із такою назвою вже існує",
        ) from exc
    if not duplicate_id:
        raise HTTPException(status_code=404, detail="Профіль не знайдено")
    profile = db.get_profile(duplicate_id)
    assert profile is not None
    return profile


@app.get("/api/analysis-profiles/{profile_id}/versions")
async def analysis_profile_versions(profile_id: str) -> list[dict[str, Any]]:
    if not db.get_profile(profile_id):
        raise HTTPException(status_code=404, detail="Профіль не знайдено")
    return db.list_profile_versions(profile_id)


def workflow_preflight(
    definition: dict[str, Any],
    *,
    import_id: str,
    message_ids: list[int] | None,
    message_count: int,
    limit_messages: bool = True,
) -> dict[str, Any]:
    validate_workflow_profile_contracts(definition)
    order = compile_workflow(definition)
    has_telegram_source = any(
        node.get("type") == "telegram_source"
        for node in definition.get("nodes", [])
    )
    if has_telegram_source:
        messages, available = db.messages_for_analysis(
            import_id,
            count=message_count if limit_messages else 10_000,
            ids=message_ids,
        )
        if not messages:
            raise WorkflowValidationError("Немає повідомлень для workflow")
    else:
        messages, available = [], 0
    corpus_tokens = estimate_tokens(
        "",
        "\n\n".join(message.get("text") or "" for message in messages),
    )
    node_map = {node["id"]: node for node in definition["nodes"]}
    incoming: dict[str, list[str]] = {node_id: [] for node_id in node_map}
    for edge in definition.get("edges", []):
        incoming[edge["target_node"]].append(edge["source_node"])
    analyzer_nodes = [
        node for node in definition["nodes"]
        if node["type"] in {"analysis_profile", "synthesis_profile"}
    ]
    estimated_tokens = 0
    estimated_costs: list[float] = []
    output_token_estimates: dict[str, int] = {}
    selected_message_total = 0
    available_message_total = 0
    for node_id in order:
        node = node_map[node_id]
        node_type = node["type"]
        upstream_tokens = sum(
            output_token_estimates.get(source_id, corpus_tokens)
            for source_id in incoming[node_id]
        )
        if node_type == "telegram_source":
            config = node.get("config") or {}
            source_import_id = config.get("import_id") or import_id
            if not db.get_import(source_import_id):
                raise WorkflowValidationError(
                    f"Source-нода {node_id} посилається на імпорт "
                    "з іншого проєкту або неіснуючий імпорт"
                )
            source_limit_messages = config.get("limit_messages")
            if source_limit_messages is None:
                source_limit_messages = limit_messages
            source_message_count = int(
                config.get("message_count") or message_count
            )
            source_messages, source_available = db.messages_for_analysis(
                source_import_id,
                count=(
                    source_message_count
                    if source_limit_messages
                    else 10_000
                ),
                ids=message_ids if source_import_id == import_id else None,
            )
            source_text = "\n\n".join(
                message.get("text") or "" for message in source_messages
            )
            source_limit_chars = config.get("limit_chars")
            if source_limit_chars is None:
                source_limit_chars = False
            if source_limit_chars:
                source_text = source_text[-int(
                    config.get("max_input_chars") or 120_000
                ):]
            source_tokens = estimate_tokens("", source_text)
            output_token_estimates[node_id] = source_tokens
            selected_message_total += len(source_messages)
            available_message_total += source_available
            continue
        if node_type == "previous_result_source":
            analysis_id = (node.get("config") or {}).get("analysis_id")
            analysis = db.get_analysis(analysis_id) if analysis_id else None
            if not analysis or not analysis.get("structured_result"):
                raise WorkflowValidationError(
                    f"Source-нода {node_id} посилається на відсутній "
                    "або неструктурований аналіз"
                )
            source_payload = json.dumps(
                analysis["structured_result"],
                ensure_ascii=False,
            )
            output_token_estimates[node_id] = estimate_tokens(
                "",
                source_payload,
            )
            finding_count = sum(
                len(result.get("findings") or [])
                for result in analysis["structured_result"].get(
                    "results",
                    [],
                )
            )
            selected_message_total += finding_count
            available_message_total += finding_count
            continue
        if node_type == "finding_collection_source":
            config = node.get("config") or {}
            findings, finding_total = db.list_intelligence_findings(
                import_id=config.get("import_id"),
                analysis_id=config.get("analysis_id"),
                workflow_run_id=config.get("workflow_run_id"),
                schema_id=config.get("schema_id"),
                finding_type=config.get("finding_type"),
                min_confidence=config.get("min_confidence"),
                search=config.get("search"),
                limit=int(config.get("limit") or 500),
            )
            if not findings:
                raise WorkflowValidationError(
                    f"Source-нода {node_id} не знайшла findings"
                )
            output_token_estimates[node_id] = estimate_tokens(
                "",
                json.dumps(findings, ensure_ascii=False),
            )
            selected_message_total += len(findings)
            available_message_total += finding_total
            continue
        if node_type in {"message_filter", "verify_evidence", "render_report"}:
            output_token_estimates[node_id] = upstream_tokens
            continue
        if node_type in {"merge_findings", "compare_findings"}:
            output_token_estimates[node_id] = upstream_tokens
            continue
        if node_type not in {"analysis_profile", "synthesis_profile"}:
            output_token_estimates[node_id] = upstream_tokens
            continue
        profile = db.get_profile(node.get("config", {}).get("profile_id"))
        input_tokens = upstream_tokens or corpus_tokens
        config = node.get("config") or {}
        if config.get("limit_chars") and config.get("max_input_chars"):
            input_tokens = min(
                input_tokens,
                max(1, int(config["max_input_chars"]) // 3),
            )
        estimated_tokens += input_tokens
        if profile:
            model = config.get("model") or profile["model"]
            output_tokens = int(
                config.get("max_tokens") or profile["max_tokens"]
            )
            cost = openrouter.estimate_cost(
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
            if cost is not None:
                estimated_costs.append(cost)
            output_token_estimates[node_id] = output_tokens
        else:
            output_token_estimates[node_id] = input_tokens
    return {
        "valid": True,
        "execution_order": order,
        "available_messages": available_message_total or available,
        "selected_messages": selected_message_total or len(messages),
        "analyzer_nodes": len(analyzer_nodes),
        "estimated_tokens": estimated_tokens,
        "estimated_cost_low": (
            sum(estimated_costs) if len(estimated_costs) == len(analyzer_nodes)
            else None
        ),
        "estimated_cost_high": (
            sum(estimated_costs) if len(estimated_costs) == len(analyzer_nodes)
            else None
        ),
    }

def validate_workflow_profile_contracts(
    definition: dict[str, Any],
) -> None:
    expected_roles = {
        "analysis_profile": "extractor",
        "synthesis_profile": "synthesizer",
    }
    for node in definition.get("nodes", []):
        expected_role = expected_roles.get(node.get("type"))
        if not expected_role:
            continue
        profile_id = node.get("config", {}).get("profile_id")
        profile = db.get_profile(profile_id) if profile_id else None
        if not profile:
            raise WorkflowValidationError(
                f"Профіль для ноди {node.get('id')} не знайдено"
            )
        if profile.get("role", "extractor") != expected_role:
            raise WorkflowValidationError(
                f"Нода {node.get('id')} потребує profile role "
                f"{expected_role}, отримано {profile.get('role')}"
            )
        try:
            schema_spec(
                profile.get(
                    "output_schema_id",
                    "telegram_analysis.v1",
                )
            )
        except ValueError as exc:
            raise WorkflowValidationError(str(exc)) from exc


def materialize_profile_versions(
    definition: dict[str, Any],
) -> dict[str, Any]:
    snapshot = deepcopy(definition)
    for node in snapshot.get("nodes", []):
        if node.get("type") not in {
            "analysis_profile",
            "synthesis_profile",
        }:
            continue
        profile_id = node.get("config", {}).get("profile_id")
        profile = db.get_profile(profile_id) if profile_id else None
        if not profile:
            raise WorkflowValidationError(
                f"Профіль для ноди {node.get('id')} не знайдено"
            )
        node.setdefault("config", {})["profile_version_id"] = profile[
            "current_version_id"
        ]
        node["config"]["profile_contract"] = {
            "role": profile.get("role", "extractor"),
            "input_kind": profile.get("input_kind", "message_collection"),
            "output_kind": profile.get("output_kind", "analysis_collection"),
            "output_schema_id": profile.get(
                "output_schema_id",
                "telegram_analysis.v1",
            ),
        }
    return snapshot


async def execute_workflow_in_background(run_id: str) -> None:
    try:
        await workflow_engine.execute(run_id)
    except Exception:
        # The engine persists the failure and node-level error for inspection.
        return


def schedule_workflow_run(run_id: str) -> None:
    task = asyncio.create_task(execute_workflow_in_background(run_id))
    background_workflow_tasks.add(task)
    task.add_done_callback(background_workflow_tasks.discard)


@app.get("/api/workflow-node-types")
async def workflow_node_types() -> list[dict[str, Any]]:
    return node_catalog()


@app.post("/api/workflows/validate")
async def validate_workflow(
    definition: WorkflowDefinitionInput,
) -> dict[str, Any]:
    try:
        payload = definition.model_dump()
        validate_workflow_profile_contracts(payload)
        order = compile_workflow(payload)
        return {"valid": True, "execution_order": order}
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/workflows")
async def list_workflows() -> list[dict[str, Any]]:
    return db.list_workflows(project_id=active_project_id())


@app.get("/api/workflows/{workflow_id}")
async def get_workflow(workflow_id: str) -> dict[str, Any]:
    workflow = db.get_workflow(workflow_id, project_id=active_project_id())
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow не знайдено")
    return workflow


@app.post("/api/workflows")
async def create_workflow(payload: WorkflowInput) -> dict[str, Any]:
    try:
        definition = payload.definition.model_dump()
        validate_workflow_profile_contracts(definition)
        compile_workflow(definition)
        workflow_id = db.create_workflow(
            name=payload.name,
            description=payload.description,
            definition=payload.definition.model_dump(),
            layout=payload.layout,
            project_id=active_project_id(),
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Workflow із такою назвою вже існує",
        ) from exc
    except Exception as exc:
        raise api_error(exc) from exc
    workflow = db.get_workflow(workflow_id)
    assert workflow is not None
    return workflow


@app.put("/api/workflows/{workflow_id}")
async def update_workflow(
    workflow_id: str,
    payload: WorkflowInput,
) -> dict[str, Any]:
    current = db.get_workflow(workflow_id, project_id=active_project_id())
    if not current:
        raise HTTPException(status_code=404, detail="Workflow не знайдено")
    if current["is_builtin"]:
        raise HTTPException(
            status_code=409,
            detail="Вбудований workflow не редагується; створіть копію",
        )
    try:
        definition = payload.definition.model_dump()
        validate_workflow_profile_contracts(definition)
        compile_workflow(definition)
        db.update_workflow(
            workflow_id,
            name=payload.name,
            description=payload.description,
            definition=payload.definition.model_dump(),
            layout=payload.layout,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Workflow із такою назвою вже існує",
        ) from exc
    except Exception as exc:
        raise api_error(exc) from exc
    updated = db.get_workflow(workflow_id)
    assert updated is not None
    return updated


@app.post("/api/workflows/{workflow_id}/duplicate")
async def duplicate_workflow(
    workflow_id: str,
    name: str | None = None,
) -> dict[str, Any]:
    try:
        current = db.get_workflow(
            workflow_id,
            project_id=active_project_id(),
        )
        if not current:
            raise HTTPException(status_code=404, detail="Workflow не знайдено")
        duplicate_id = db.duplicate_workflow(
            workflow_id,
            name=name,
            project_id=active_project_id(),
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=409,
            detail="Workflow із такою назвою вже існує",
        ) from exc
    if not duplicate_id:
        raise HTTPException(status_code=404, detail="Workflow не знайдено")
    workflow = db.get_workflow(duplicate_id)
    assert workflow is not None
    return workflow


@app.delete("/api/workflows/{workflow_id}")
async def archive_workflow(workflow_id: str) -> dict[str, bool]:
    current = db.get_workflow(workflow_id, project_id=active_project_id())
    if current and current["is_builtin"]:
        raise HTTPException(
            status_code=409,
            detail="Вбудований workflow не можна архівувати",
        )
    if not db.archive_workflow(workflow_id):
        raise HTTPException(status_code=404, detail="Workflow не знайдено")
    return {"ok": True}


@app.post("/api/workflow-runs/preview")
async def preview_workflow_run(payload: WorkflowRunInput) -> dict[str, Any]:
    workflow = db.get_workflow(
        payload.workflow_id,
        project_id=active_project_id(),
    )
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow не знайдено")
    if not db.get_import(payload.import_id):
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    try:
        return workflow_preflight(
            workflow["definition"],
            import_id=payload.import_id,
            message_ids=payload.message_ids,
            message_count=payload.message_count,
            limit_messages=payload.limit_messages,
        )
    except Exception as exc:
        raise api_error(exc) from exc


@app.post("/api/workflow-runs")
async def start_workflow_run(payload: WorkflowRunInput) -> dict[str, Any]:
    workflow = db.get_workflow(
        payload.workflow_id,
        project_id=active_project_id(),
    )
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow не знайдено")
    if not db.get_import(payload.import_id):
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    try:
        preflight = workflow_preflight(
            workflow["definition"],
            import_id=payload.import_id,
            message_ids=payload.message_ids,
            message_count=payload.message_count,
            limit_messages=payload.limit_messages,
        )
        if (
            payload.max_cost_usd is not None
            and preflight["estimated_cost_high"] is not None
            and preflight["estimated_cost_high"] > payload.max_cost_usd
        ):
            raise WorkflowValidationError(
                "Оцінка вартості перевищує заданий hard budget"
            )
        snapshot = materialize_profile_versions(workflow["definition"])
        runtime_input = {
            **payload.model_dump(),
            "import_id": payload.import_id,
        }
        run_id = db.create_workflow_run(
            workflow_version_id=workflow["current_version_id"],
            import_id=payload.import_id,
            definition_snapshot=snapshot,
            input_payload=runtime_input,
            estimated_tokens=preflight["estimated_tokens"],
            estimated_cost_low=preflight["estimated_cost_low"],
            estimated_cost_high=preflight["estimated_cost_high"],
            project_id=active_project_id(),
        )
        schedule_workflow_run(run_id)
        run = db.get_workflow_run(run_id)
        assert run is not None
        return run
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/workflow-runs")
async def list_workflow_runs(
    limit: Annotated[int, Query(ge=1, le=200)] = 10,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    items, total = db.list_workflow_runs(
        limit=limit,
        offset=offset,
        project_id=active_project_id(),
    )
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/workflow-runs/{run_id}")
async def get_workflow_run(run_id: str) -> dict[str, Any]:
    run = db.get_workflow_run(run_id, project_id=active_project_id())
    if not run:
        raise HTTPException(status_code=404, detail="Workflow run не знайдено")
    return run


@app.get("/api/workflow-artifacts/{artifact_id}")
async def get_workflow_artifact(artifact_id: str) -> dict[str, Any]:
    artifact = db.get_artifact(artifact_id)
    if (
        not artifact
        or not db.get_workflow_run(
            artifact["workflow_run_id"],
            project_id=active_project_id(),
        )
    ):
        raise HTTPException(status_code=404, detail="Artifact не знайдено")
    return artifact


@app.post("/api/workflow-runs/{run_id}/nodes/{node_id}/retry")
async def retry_workflow_node(run_id: str, node_id: str) -> dict[str, Any]:
    original = db.get_workflow_run(run_id, project_id=active_project_id())
    if not original:
        raise HTTPException(status_code=404, detail="Workflow run не знайдено")
    if node_id not in {
        node["id"] for node in original["definition_snapshot"]["nodes"]
    }:
        raise HTTPException(status_code=404, detail="Нода не знайдена")
    runtime_input = {
        **original["input"],
        "reuse_cache": True,
        "invalidate_node_ids": [node_id],
    }
    retry_id = db.create_workflow_run(
        workflow_version_id=original["workflow_version_id"],
        import_id=original["import_id"],
        definition_snapshot=original["definition_snapshot"],
        input_payload=runtime_input,
        estimated_tokens=original["estimated_tokens"],
        estimated_cost_low=original["estimated_cost_low"],
        estimated_cost_high=original["estimated_cost_high"],
        retry_of_run_id=run_id,
        project_id=active_project_id(),
    )
    schedule_workflow_run(retry_id)
    retry = db.get_workflow_run(retry_id)
    assert retry is not None
    return retry


@app.post("/api/analyses/preview")
async def preview_analysis(payload: AnalysisInput) -> dict[str, Any]:
    preview = await prepare_analysis(payload)
    profile = db.get_profile(payload.profile_id) if payload.profile_id else None
    output_mode = (
        payload.output_mode
        or (profile["output_mode"] if profile else "markdown")
    )
    estimated_cost = openrouter.estimate_cost(
        model=payload.model,
        input_tokens=preview["estimated_tokens"],
        output_tokens=preview["effective_max_tokens"],
    )
    result = {
        key: value
        for key, value in preview.items()
        if key not in {"prompt", "import"}
    }
    result.update(
        {
            "output_mode": output_mode,
            "estimated_cost": estimated_cost,
            "pipeline": [
                "telegram_source",
                "analysis_profile",
                "verify_evidence",
                "render_report",
            ],
        }
    )
    return result


@app.post("/api/analyses")
async def create_analysis(payload: AnalysisInput) -> dict[str, Any]:
    prepared = await prepare_analysis(payload)
    try:
        template = db.get_workflow("builtin-workflow-general-analysis")
        if not template:
            raise WorkflowValidationError(
                "Системний workflow General Analysis не знайдено"
            )
        snapshot = simple_workflow_snapshot(payload.profile_id)
        if payload.profile_id:
            snapshot = materialize_profile_versions(snapshot)
        runtime_input = analysis_runtime_input(payload)
        run_id = db.create_workflow_run(
            workflow_version_id=template["current_version_id"],
            import_id=payload.import_id,
            definition_snapshot=snapshot,
            input_payload=runtime_input,
            estimated_tokens=prepared["estimated_tokens"],
            project_id=active_project_id(),
        )
        result = await workflow_engine.execute(run_id)
        return {
            **result,
            "result_html": render_markdown(result["result"]),
        }
    except Exception as exc:
        raise api_error(exc) from exc


@app.get("/api/analyses")
async def list_analyses(import_id: str | None = None) -> list[dict[str, Any]]:
    return [
        serialize_analysis(item)
        for item in db.list_analyses(import_id)
    ]


@app.get("/api/analysis-options")
async def list_analysis_options() -> list[dict[str, Any]]:
    imports = {
        item["id"]: item
        for item in db.list_imports()
    }
    return [
        {
            "id": item["id"],
            "import_id": item["import_id"],
            "import_title": (
                imports.get(item["import_id"], {}).get("chat_title")
                or "Telegram import"
            ),
            "profile_id": item.get("profile_id"),
            "model": item["model"],
            "created_at": item["created_at"],
            "has_structured_result": bool(item.get("structured_result")),
        }
        for item in db.list_analyses()
    ]


@app.get("/api/intelligence-findings/facets")
async def intelligence_finding_facets() -> dict[str, list[str]]:
    return db.intelligence_finding_facets()


@app.get("/api/intelligence-findings")
async def list_intelligence_findings(
    import_id: str | None = None,
    analysis_id: str | None = None,
    workflow_run_id: str | None = None,
    schema_id: str | None = None,
    finding_type: str | None = None,
    min_confidence: Annotated[float | None, Query(ge=0, le=1)] = None,
    search: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    items, total = db.list_intelligence_findings(
        import_id=import_id,
        analysis_id=analysis_id,
        workflow_run_id=workflow_run_id,
        schema_id=schema_id,
        finding_type=finding_type,
        min_confidence=min_confidence,
        search=search,
        limit=limit,
        offset=offset,
    )
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@app.get("/api/intelligence-findings/{finding_id}/sources")
async def intelligence_finding_sources(
    finding_id: str,
) -> dict[str, Any]:
    finding = db.get_intelligence_finding(finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Знахідку не знайдено")
    sources = db.intelligence_finding_sources(finding_id)
    assert sources is not None
    return {"finding": finding, "items": sources}


@app.get("/api/analyses/{analysis_id}/export")
async def download_analysis(
    analysis_id: str,
    format: str = "md",
) -> Response:
    analysis = db.get_analysis(analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Аналіз не знайдено")
    import_info = db.get_import(analysis["import_id"])
    if not import_info:
        raise HTTPException(status_code=404, detail="Імпорт не знайдено")
    try:
        content, media_type, filename = export_analysis(
            analysis,
            import_info,
            format,
        )
    except Exception as exc:
        raise api_error(exc) from exc
    return Response(
        content,
        media_type=media_type,
        headers=attachment_headers(filename),
    )


STATIC_DIR = Path(__file__).parent / "static"
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
