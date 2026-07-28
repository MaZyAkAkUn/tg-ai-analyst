from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Sequence
from uuid import uuid4

from app.builtin_profiles import (
    BUILTIN_PROFILES,
    legacy_payload_to_definition,
    profile_definition,
)

DEFAULT_PROJECT_ID = "default-project"


SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#9cff57',
    is_archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS imports (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id),
    chat_input TEXT NOT NULL,
    chat_id INTEGER NOT NULL,
    chat_title TEXT NOT NULL,
    chat_username TEXT,
    chat_kind TEXT,
    avatar_data_url TEXT,
    requested_count INTEGER NOT NULL,
    imported_count INTEGER NOT NULL DEFAULT 0,
    filters_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    import_id TEXT NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    telegram_message_id INTEGER NOT NULL,
    chat_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    sender_id INTEGER,
    sender_name TEXT,
    sender_username TEXT,
    text TEXT NOT NULL,
    reply_to_message_id INTEGER,
    views INTEGER,
    forwards INTEGER,
    has_media INTEGER NOT NULL DEFAULT 0,
    media_type TEXT,
    link TEXT,
    raw_json TEXT NOT NULL,
    UNIQUE(import_id, telegram_message_id)
);

CREATE INDEX IF NOT EXISTS idx_messages_import_date
ON messages(import_id, date, telegram_message_id);

CREATE INDEX IF NOT EXISTS idx_messages_sender
ON messages(import_id, sender_id);

CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id),
    import_id TEXT NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    profile_id TEXT,
    model TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    instruction TEXT NOT NULL,
    options_json TEXT NOT NULL,
    message_count INTEGER NOT NULL DEFAULT 500,
    request_chars INTEGER NOT NULL,
    included_count INTEGER NOT NULL,
    truncated INTEGER NOT NULL DEFAULT 0,
    result TEXT NOT NULL,
    usage_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runtime_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    model TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    instruction TEXT NOT NULL,
    options_json TEXT NOT NULL,
    limit_messages INTEGER NOT NULL DEFAULT 1,
    message_count INTEGER NOT NULL,
    limit_chars INTEGER NOT NULL DEFAULT 1,
    max_input_chars INTEGER NOT NULL,
    temperature REAL NOT NULL,
    max_tokens INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_profile_versions (
    id TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL REFERENCES analysis_profiles(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    definition_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(profile_id, version)
);

CREATE TABLE IF NOT EXISTS workflows (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id),
    slug TEXT UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT NOT NULL DEFAULT '',
    is_builtin INTEGER NOT NULL DEFAULT 0,
    is_archived INTEGER NOT NULL DEFAULT 0,
    current_version_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_versions (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    definition_json TEXT NOT NULL,
    layout_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(workflow_id, version)
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id),
    workflow_version_id TEXT NOT NULL REFERENCES workflow_versions(id),
    import_id TEXT NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    definition_snapshot_json TEXT NOT NULL,
    input_json TEXT NOT NULL,
    estimated_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_low REAL,
    estimated_cost_high REAL,
    actual_cost REAL,
    result_analysis_id TEXT,
    error TEXT,
    retry_of_run_id TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS node_runs (
    id TEXT PRIMARY KEY,
    workflow_run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
    node_id TEXT NOT NULL,
    node_type TEXT NOT NULL,
    status TEXT NOT NULL,
    cache_key TEXT,
    cache_hit INTEGER NOT NULL DEFAULT 0,
    input_artifact_ids_json TEXT NOT NULL DEFAULT '[]',
    output_artifact_ids_json TEXT NOT NULL DEFAULT '[]',
    metrics_json TEXT NOT NULL DEFAULT '{}',
    error TEXT,
    started_at TEXT,
    finished_at TEXT,
    UNIQUE(workflow_run_id, node_id)
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    workflow_run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
    node_run_id TEXT NOT NULL REFERENCES node_runs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL,
    provenance_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_artifacts_run
ON artifacts(workflow_run_id, node_run_id);

CREATE TABLE IF NOT EXISTS node_cache (
    cache_key TEXT PRIMARY KEY,
    artifact_kind TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS intelligence_findings (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES projects(id),
    analysis_id TEXT NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    workflow_run_id TEXT,
    import_id TEXT NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    profile_id TEXT,
    profile_version_id TEXT,
    schema_id TEXT NOT NULL,
    result_index INTEGER NOT NULL,
    finding_index INTEGER NOT NULL,
    finding_type TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    source_refs_json TEXT NOT NULL,
    entities_json TEXT NOT NULL,
    event_time TEXT,
    confidence REAL NOT NULL,
    evidence_type TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    details_json TEXT NOT NULL,
    validation_json TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(analysis_id, result_index, finding_index)
);

CREATE INDEX IF NOT EXISTS idx_intelligence_findings_import
ON intelligence_findings(import_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_intelligence_findings_schema_type
ON intelligence_findings(schema_id, finding_type, confidence DESC);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def init(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            for table in (
                "imports",
                "analyses",
                "workflows",
                "workflow_runs",
                "intelligence_findings",
            ):
                self._ensure_column(connection, table, "project_id", "TEXT")
            for column, declaration in {
                "chat_username": "TEXT",
                "chat_kind": "TEXT",
                "avatar_data_url": "TEXT",
            }.items():
                self._ensure_column(connection, "imports", column, declaration)
            self._ensure_column(
                connection,
                "analyses",
                "profile_id",
                "TEXT",
            )
            self._ensure_column(
                connection,
                "analyses",
                "message_count",
                "INTEGER NOT NULL DEFAULT 500",
            )
            self._ensure_column(connection, "analyses", "workflow_run_id", "TEXT")
            self._ensure_column(
                connection,
                "analyses",
                "structured_result_json",
                "TEXT",
            )
            profile_columns = {
                "slug": "TEXT",
                "description": "TEXT NOT NULL DEFAULT ''",
                "category": "TEXT NOT NULL DEFAULT 'custom'",
                "is_builtin": "INTEGER NOT NULL DEFAULT 0",
                "is_archived": "INTEGER NOT NULL DEFAULT 0",
                "current_version_id": "TEXT",
                "output_mode": "TEXT NOT NULL DEFAULT 'markdown'",
                "evidence_rules": "TEXT NOT NULL DEFAULT ''",
                "relevance_rules": "TEXT NOT NULL DEFAULT ''",
                "limit_messages": "INTEGER NOT NULL DEFAULT 1",
                "limit_chars": "INTEGER NOT NULL DEFAULT 1",
            }
            for column, declaration in profile_columns.items():
                self._ensure_column(
                    connection,
                    "analysis_profiles",
                    column,
                    declaration,
                )
            self._migrate_profile_versions(connection)
            self._seed_builtin_profiles(connection)
            self._seed_builtin_workflows(connection)
            self._migrate_projects(connection)
            self._backfill_intelligence_findings(connection)
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_imports_project_created
                ON imports(project_id, created_at DESC)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_analyses_project_created
                ON analyses(project_id, created_at DESC)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_workflow_runs_project_created
                ON workflow_runs(project_id, created_at DESC)
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_findings_project_created
                ON intelligence_findings(project_id, created_at DESC)
                """
            )
            connection.execute(
                """
                UPDATE workflow_runs
                SET status = 'interrupted',
                    error = COALESCE(error, 'Застосунок перезапущено під час виконання'),
                    finished_at = COALESCE(finished_at, ?)
                WHERE status = 'running'
                """,
                (utc_now(),),
            )

    @staticmethod
    def _migrate_projects(connection: sqlite3.Connection) -> None:
        now = utc_now()
        connection.execute(
            """
            INSERT OR IGNORE INTO projects (
                id, name, description, color, is_archived, created_at, updated_at
            ) VALUES (?, 'Default', 'Мігровані та загальні дані', '#9cff57', 0, ?, ?)
            """,
            (DEFAULT_PROJECT_ID, now, now),
        )
        connection.execute(
            "UPDATE imports SET project_id = ? WHERE project_id IS NULL",
            (DEFAULT_PROJECT_ID,),
        )
        connection.execute(
            """
            UPDATE analyses
            SET project_id = COALESCE(
                (SELECT i.project_id FROM imports i WHERE i.id = analyses.import_id),
                ?
            )
            WHERE project_id IS NULL
            """,
            (DEFAULT_PROJECT_ID,),
        )
        connection.execute(
            """
            UPDATE workflow_runs
            SET project_id = COALESCE(
                (SELECT i.project_id FROM imports i WHERE i.id = workflow_runs.import_id),
                ?
            )
            WHERE project_id IS NULL
            """,
            (DEFAULT_PROJECT_ID,),
        )
        connection.execute(
            """
            UPDATE intelligence_findings
            SET project_id = COALESCE(
                (SELECT i.project_id FROM imports i
                 WHERE i.id = intelligence_findings.import_id),
                ?
            )
            WHERE project_id IS NULL
            """,
            (DEFAULT_PROJECT_ID,),
        )
        connection.execute(
            """
            UPDATE workflows
            SET project_id = ?
            WHERE project_id IS NULL AND is_builtin = 0
            """,
            (DEFAULT_PROJECT_ID,),
        )
        active = connection.execute(
            "SELECT value FROM runtime_settings WHERE key = 'active_project_id'"
        ).fetchone()
        active_exists = (
            connection.execute(
                "SELECT 1 FROM projects WHERE id = ? AND is_archived = 0",
                (active["value"],),
            ).fetchone()
            if active
            else None
        )
        if not active_exists:
            connection.execute(
                """
                INSERT INTO runtime_settings (key, value, updated_at)
                VALUES ('active_project_id', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (DEFAULT_PROJECT_ID, now),
            )

    @staticmethod
    def _ensure_column(
        connection: sqlite3.Connection,
        table: str,
        column: str,
        declaration: str,
    ) -> None:
        columns = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
        }
        if column not in columns:
            connection.execute(
                f"ALTER TABLE {table} ADD COLUMN {column} {declaration}"
            )

    @staticmethod
    def _profile_payload_from_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        return {
            "name": item["name"],
            "description": item.get("description") or "",
            "category": item.get("category") or "custom",
            "model": item["model"],
            "system_prompt": item["system_prompt"],
            "instruction": item["instruction"],
            "options": json.loads(item["options_json"]),
            "limit_messages": bool(item.get("limit_messages", 1)),
            "message_count": item["message_count"],
            "limit_chars": bool(item.get("limit_chars", 1)),
            "max_input_chars": item["max_input_chars"],
            "temperature": item["temperature"],
            "max_tokens": item["max_tokens"],
            "output_mode": item.get("output_mode") or "markdown",
            "evidence_rules": item.get("evidence_rules") or "",
            "relevance_rules": item.get("relevance_rules") or "",
        }

    def _migrate_profile_versions(self, connection: sqlite3.Connection) -> None:
        rows = connection.execute("SELECT * FROM analysis_profiles").fetchall()
        for row in rows:
            profile_id = row["id"]
            current_version_id = row["current_version_id"]
            if current_version_id:
                exists = connection.execute(
                    "SELECT 1 FROM analysis_profile_versions WHERE id = ?",
                    (current_version_id,),
                ).fetchone()
                if exists:
                    continue
            version_id = str(uuid4())
            payload = self._profile_payload_from_row(row)
            connection.execute(
                """
                INSERT INTO analysis_profile_versions (
                    id, profile_id, version, definition_json, created_at
                ) VALUES (?, ?, 1, ?, ?)
                """,
                (
                    version_id,
                    profile_id,
                    json.dumps(
                        legacy_payload_to_definition(payload),
                        ensure_ascii=False,
                    ),
                    row["created_at"],
                ),
            )
            connection.execute(
                """
                UPDATE analysis_profiles
                SET current_version_id = ?,
                    slug = COALESCE(slug, ?)
                WHERE id = ?
                """,
                (version_id, f"user-{profile_id}", profile_id),
            )

    def _seed_builtin_profiles(self, connection: sqlite3.Connection) -> None:
        now = utc_now()
        for profile in BUILTIN_PROFILES:
            profile_id = f"builtin-profile-{profile['slug']}"
            version_id = f"builtin-profile-version-{profile['slug']}-1"
            existing = connection.execute(
                "SELECT * FROM analysis_profiles WHERE slug = ?",
                (profile["slug"],),
            ).fetchone()
            if existing:
                self._sync_builtin_profile(
                    connection,
                    existing,
                    profile,
                    now,
                )
                continue
            connection.execute(
                """
                INSERT INTO analysis_profiles (
                    id, name, model, system_prompt, instruction, options_json,
                    limit_messages, message_count, limit_chars, max_input_chars,
                    temperature, max_tokens,
                    created_at, updated_at, slug, description, category,
                    is_builtin, is_archived, current_version_id, output_mode,
                    evidence_rules, relevance_rules
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          1, 0, ?, ?, ?, ?)
                """,
                (
                    profile_id,
                    profile["name"],
                    profile["model"],
                    profile["system_prompt"],
                    profile["instruction"],
                    json.dumps(profile["options"], ensure_ascii=False),
                    int(profile.get("limit_messages", True)),
                    profile["message_count"],
                    int(profile.get("limit_chars", True)),
                    profile["max_input_chars"],
                    profile["temperature"],
                    profile["max_tokens"],
                    now,
                    now,
                    profile["slug"],
                    profile["description"],
                    profile["category"],
                    version_id,
                    profile["output_mode"],
                    profile["evidence_rules"],
                    profile["relevance_rules"],
                ),
            )
            connection.execute(
                """
                INSERT INTO analysis_profile_versions (
                    id, profile_id, version, definition_json, created_at
                ) VALUES (?, ?, 1, ?, ?)
                """,
                (
                    version_id,
                    profile_id,
                    json.dumps(profile_definition(profile), ensure_ascii=False),
                    now,
                ),
            )

    @staticmethod
    def _sync_builtin_profile(
        connection: sqlite3.Connection,
        existing: sqlite3.Row,
        profile: dict[str, Any],
        now: str,
    ) -> None:
        desired_definition = profile_definition(profile)
        current_version = None
        if existing["current_version_id"]:
            current_version = connection.execute(
                """
                SELECT definition_json
                FROM analysis_profile_versions
                WHERE id = ?
                """,
                (existing["current_version_id"],),
            ).fetchone()
        current_definition = (
            json.loads(current_version["definition_json"])
            if current_version
            else None
        )
        version_id = existing["current_version_id"]
        if current_definition != desired_definition:
            next_version = connection.execute(
                """
                SELECT COALESCE(MAX(version), 0) + 1
                FROM analysis_profile_versions
                WHERE profile_id = ?
                """,
                (existing["id"],),
            ).fetchone()[0]
            version_id = (
                f"builtin-profile-version-{profile['slug']}-{next_version}"
            )
            connection.execute(
                """
                INSERT INTO analysis_profile_versions (
                    id, profile_id, version, definition_json, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    version_id,
                    existing["id"],
                    next_version,
                    json.dumps(desired_definition, ensure_ascii=False),
                    now,
                ),
            )

        connection.execute(
            """
            UPDATE analysis_profiles SET
                name = ?, model = ?, system_prompt = ?, instruction = ?,
                options_json = ?, limit_messages = ?, message_count = ?,
                limit_chars = ?, max_input_chars = ?, temperature = ?,
                max_tokens = ?, updated_at = ?, description = ?,
                category = ?, is_builtin = 1, is_archived = 0,
                current_version_id = ?, output_mode = ?,
                evidence_rules = ?, relevance_rules = ?
            WHERE id = ?
            """,
            (
                profile["name"],
                profile["model"],
                profile["system_prompt"],
                profile["instruction"],
                json.dumps(profile["options"], ensure_ascii=False),
                int(profile.get("limit_messages", True)),
                profile["message_count"],
                int(profile.get("limit_chars", True)),
                profile["max_input_chars"],
                profile["temperature"],
                profile["max_tokens"],
                now,
                profile["description"],
                profile["category"],
                version_id,
                profile["output_mode"],
                profile["evidence_rules"],
                profile["relevance_rules"],
                existing["id"],
            ),
        )

    @staticmethod
    def _simple_workflow_definition(profile_id: str) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "nodes": [
                {"id": "source", "type": "telegram_source", "config": {}},
                {
                    "id": "analyze",
                    "type": "analysis_profile",
                    "config": {"profile_id": profile_id},
                },
                {"id": "verify", "type": "verify_evidence", "config": {}},
                {"id": "report", "type": "render_report", "config": {}},
            ],
            "edges": [
                {
                    "id": "source-analyze",
                    "source_node": "source",
                    "source_port": "messages",
                    "target_node": "analyze",
                    "target_port": "messages",
                },
                {
                    "id": "analyze-verify",
                    "source_node": "analyze",
                    "source_port": "analyses",
                    "target_node": "verify",
                    "target_port": "analyses",
                },
                {
                    "id": "verify-report",
                    "source_node": "verify",
                    "source_port": "analyses",
                    "target_node": "report",
                    "target_port": "analyses",
                },
            ],
        }

    @staticmethod
    def _insight_miner_workflow_definition() -> dict[str, Any]:
        extractor_profiles = {
            "practical": "builtin-profile-insight-practical",
            "risks": "builtin-profile-insight-risks-failures",
            "patterns": "builtin-profile-insight-patterns-opportunities",
        }
        nodes = [
            {"id": "source", "type": "telegram_source", "config": {}},
            *[
                {
                    "id": node_id,
                    "type": "analysis_profile",
                    "config": {"profile_id": profile_id},
                }
                for node_id, profile_id in extractor_profiles.items()
            ],
            {"id": "merge", "type": "merge_findings", "config": {}},
            {
                "id": "synthesize",
                "type": "synthesis_profile",
                "config": {
                    "profile_id": "builtin-profile-insight-synthesizer"
                },
            },
            {"id": "verify", "type": "verify_evidence", "config": {}},
            {"id": "report", "type": "render_report", "config": {}},
        ]
        edges = [
            *[
                {
                    "id": f"source-{node_id}",
                    "source_node": "source",
                    "source_port": "messages",
                    "target_node": node_id,
                    "target_port": "messages",
                }
                for node_id in extractor_profiles
            ],
            *[
                {
                    "id": f"{node_id}-merge",
                    "source_node": node_id,
                    "source_port": "analyses",
                    "target_node": "merge",
                    "target_port": "analyses",
                }
                for node_id in extractor_profiles
            ],
            {
                "id": "merge-synthesize",
                "source_node": "merge",
                "source_port": "analyses",
                "target_node": "synthesize",
                "target_port": "analyses",
            },
            {
                "id": "synthesize-verify",
                "source_node": "synthesize",
                "source_port": "analyses",
                "target_node": "verify",
                "target_port": "analyses",
            },
            {
                "id": "verify-report",
                "source_node": "verify",
                "source_port": "analyses",
                "target_node": "report",
                "target_port": "analyses",
            },
        ]
        return {"schema_version": 1, "nodes": nodes, "edges": edges}

    def _seed_builtin_workflows(self, connection: sqlite3.Connection) -> None:
        templates = [
            (
                "general-analysis",
                "General Analysis",
                "Загальний доказовий аналіз Telegram-корпусу.",
                "builtin-profile-general-analysis",
            ),
            (
                "tasks-decisions",
                "Tasks & Decisions",
                "Рішення, задачі, блокери та відкриті питання.",
                "builtin-profile-tasks-decisions",
            ),
            (
                "osint-briefing",
                "OSINT Briefing",
                "OSINT-сигнали з перевіркою джерельних посилань.",
                "builtin-profile-osint-signals",
            ),
            (
                "insight-miner-v1",
                "Insight Miner v1",
                "Паралельно витягує практики, ризики та патерни, "
                "після чого формує доказовий Insight Digest.",
                None,
            ),
        ]
        now = utc_now()
        for slug, name, description, profile_id in templates:
            if connection.execute(
                "SELECT 1 FROM workflows WHERE slug = ?", (slug,)
            ).fetchone():
                continue
            workflow_id = f"builtin-workflow-{slug}"
            version_id = f"builtin-workflow-version-{slug}-1"
            if slug == "insight-miner-v1":
                definition = self._insight_miner_workflow_definition()
                layout = {
                    "source": {"x": 60, "y": 260},
                    "practical": {"x": 330, "y": 80},
                    "risks": {"x": 330, "y": 260},
                    "patterns": {"x": 330, "y": 440},
                    "merge": {"x": 620, "y": 260},
                    "synthesize": {"x": 890, "y": 260},
                    "verify": {"x": 1160, "y": 260},
                    "report": {"x": 1430, "y": 260},
                }
            else:
                assert profile_id is not None
                definition = self._simple_workflow_definition(profile_id)
                layout = {
                    "source": {"x": 80, "y": 140},
                    "analyze": {"x": 350, "y": 140},
                    "verify": {"x": 620, "y": 140},
                    "report": {"x": 890, "y": 140},
                }
            connection.execute(
                """
                INSERT INTO workflows (
                    id, slug, name, description, is_builtin, is_archived,
                    current_version_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 1, 0, ?, ?, ?)
                """,
                (
                    workflow_id,
                    slug,
                    name,
                    description,
                    version_id,
                    now,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO workflow_versions (
                    id, workflow_id, version, definition_json, layout_json,
                    created_at
                ) VALUES (?, ?, 1, ?, ?, ?)
                """,
                (
                    version_id,
                    workflow_id,
                    json.dumps(definition, ensure_ascii=False),
                    json.dumps(layout, ensure_ascii=False),
                    now,
                ),
            )

    def get_settings(self) -> dict[str, str]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT key, value FROM runtime_settings"
            ).fetchall()
        return {row["key"]: row["value"] for row in rows}

    def save_settings(self, values: dict[str, str | int | None]) -> None:
        now = utc_now()
        items = [
            (key, str(value), now)
            for key, value in values.items()
            if value is not None and str(value).strip()
        ]
        if not items:
            return
        with self.connect() as connection:
            connection.executemany(
                """
                INSERT INTO runtime_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                items,
            )

    def get_active_project_id(self) -> str:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT p.id
                FROM projects p
                JOIN runtime_settings s
                  ON s.key = 'active_project_id' AND s.value = p.id
                WHERE p.is_archived = 0
                """
            ).fetchone()
        return row["id"] if row else DEFAULT_PROJECT_ID

    def list_projects(self, include_archived: bool = False) -> list[dict[str, Any]]:
        where = "" if include_archived else "WHERE p.is_archived = 0"
        active_id = self.get_active_project_id()
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT p.*,
                       (SELECT COUNT(*) FROM imports i
                        WHERE i.project_id = p.id) AS import_count,
                       (SELECT COUNT(*) FROM analyses a
                        WHERE a.project_id = p.id) AS analysis_count,
                       (SELECT COUNT(*) FROM workflow_runs r
                        WHERE r.project_id = p.id) AS run_count
                FROM projects p
                {where}
                ORDER BY p.is_archived, p.created_at, p.name COLLATE NOCASE
                """
            ).fetchall()
        return [
            {
                **dict(row),
                "is_archived": bool(row["is_archived"]),
                "is_active": row["id"] == active_id,
            }
            for row in rows
        ]

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["is_archived"] = bool(item["is_archived"])
        item["is_active"] = item["id"] == self.get_active_project_id()
        return item

    def create_project(
        self,
        *,
        name: str,
        description: str = "",
        color: str = "#9cff57",
    ) -> str:
        project_id = str(uuid4())
        now = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO projects (
                    id, name, description, color, is_archived, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    project_id,
                    name.strip(),
                    description.strip(),
                    color,
                    now,
                    now,
                ),
            )
        return project_id

    def update_project(
        self,
        project_id: str,
        *,
        name: str,
        description: str,
        color: str,
    ) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE projects
                SET name = ?, description = ?, color = ?, updated_at = ?
                WHERE id = ? AND is_archived = 0
                """,
                (
                    name.strip(),
                    description.strip(),
                    color,
                    utc_now(),
                    project_id,
                ),
            )
        return cursor.rowcount > 0

    def set_active_project(self, project_id: str) -> bool:
        with self.connect() as connection:
            exists = connection.execute(
                "SELECT 1 FROM projects WHERE id = ? AND is_archived = 0",
                (project_id,),
            ).fetchone()
            if not exists:
                return False
            connection.execute(
                """
                INSERT INTO runtime_settings (key, value, updated_at)
                VALUES ('active_project_id', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (project_id, utc_now()),
            )
        return True

    def archive_project(self, project_id: str) -> bool:
        if project_id == DEFAULT_PROJECT_ID:
            return False
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE projects
                SET is_archived = 1, updated_at = ?
                WHERE id = ? AND is_archived = 0
                """,
                (utc_now(), project_id),
            )
        if cursor.rowcount and self.get_active_project_id() == project_id:
            self.set_active_project(DEFAULT_PROJECT_ID)
        return cursor.rowcount > 0

    def create_import(
        self,
        *,
        chat_input: str,
        chat_id: int,
        chat_title: str,
        chat_username: str | None = None,
        chat_kind: str | None = None,
        avatar_data_url: str | None = None,
        requested_count: int,
        filters: dict[str, Any],
        project_id: str | None = None,
    ) -> str:
        import_id = str(uuid4())
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO imports (
                    id, project_id, chat_input, chat_id, chat_title,
                    chat_username, chat_kind, avatar_data_url, requested_count,
                    filters_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    import_id,
                    project_id,
                    chat_input,
                    chat_id,
                    chat_title,
                    chat_username,
                    chat_kind,
                    avatar_data_url,
                    requested_count,
                    json.dumps(filters, ensure_ascii=False),
                    utc_now(),
                ),
            )
        return import_id

    def add_messages(self, import_id: str, messages: Sequence[dict[str, Any]]) -> int:
        if not messages:
            return 0
        values = [
            (
                import_id,
                item["telegram_message_id"],
                item["chat_id"],
                item["date"],
                item.get("sender_id"),
                item.get("sender_name"),
                item.get("sender_username"),
                item.get("text") or "",
                item.get("reply_to_message_id"),
                item.get("views"),
                item.get("forwards"),
                int(bool(item.get("has_media"))),
                item.get("media_type"),
                item.get("link"),
                json.dumps(item.get("raw", {}), ensure_ascii=False),
            )
            for item in messages
        ]
        with self.connect() as connection:
            before = connection.total_changes
            connection.executemany(
                """
                INSERT OR IGNORE INTO messages (
                    import_id, telegram_message_id, chat_id, date,
                    sender_id, sender_name, sender_username, text,
                    reply_to_message_id, views, forwards, has_media,
                    media_type, link, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
            inserted = connection.total_changes - before
            connection.execute(
                "UPDATE imports SET imported_count = ? WHERE id = ?",
                (inserted, import_id),
            )
        return inserted

    def list_imports(self, project_id: str | None = None) -> list[dict[str, Any]]:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM imports
                WHERE project_id = ?
                ORDER BY created_at DESC
                """,
                (project_id,),
            ).fetchall()
        return [self._import_row(row) for row in rows]

    def get_import(
        self,
        import_id: str,
        project_id: str | None = None,
    ) -> dict[str, Any] | None:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM imports WHERE id = ? AND project_id = ?",
                (import_id, project_id),
            ).fetchone()
        return self._import_row(row) if row else None

    def update_import_identity(
        self,
        import_id: str,
        *,
        chat_title: str,
        chat_username: str | None,
        chat_kind: str | None,
        avatar_data_url: str | None,
        project_id: str | None = None,
    ) -> bool:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE imports
                SET chat_title = ?, chat_username = ?, chat_kind = ?,
                    avatar_data_url = COALESCE(?, avatar_data_url)
                WHERE id = ? AND project_id = ?
                """,
                (
                    chat_title,
                    chat_username,
                    chat_kind,
                    avatar_data_url,
                    import_id,
                    project_id,
                ),
            )
        return cursor.rowcount > 0

    def delete_import(
        self,
        import_id: str,
        project_id: str | None = None,
    ) -> bool:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM imports WHERE id = ? AND project_id = ?",
                (import_id, project_id),
            )
        return cursor.rowcount > 0

    def list_messages(
        self,
        import_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        search: str | None = None,
        sender_id: int | None = None,
        ids: Sequence[int] | None = None,
        chronological: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses = ["import_id = ?"]
        params: list[Any] = [import_id]
        if search:
            clauses.append("(text LIKE ? OR sender_name LIKE ? OR sender_username LIKE ?)")
            pattern = f"%{search}%"
            params.extend([pattern, pattern, pattern])
        if sender_id is not None:
            clauses.append("sender_id = ?")
            params.append(sender_id)
        if ids:
            placeholders = ",".join("?" for _ in ids)
            clauses.append(f"id IN ({placeholders})")
            params.extend(ids)
        where = " AND ".join(clauses)
        direction = "ASC" if chronological else "DESC"
        with self.connect() as connection:
            total = connection.execute(
                f"SELECT COUNT(*) FROM messages WHERE {where}", params
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT * FROM messages
                WHERE {where}
                ORDER BY date {direction}, telegram_message_id {direction}
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return [self._message_row(row) for row in rows], total

    def all_messages(
        self, import_id: str, ids: Sequence[int] | None = None
    ) -> list[dict[str, Any]]:
        messages, _ = self.list_messages(
            import_id,
            limit=1_000_000,
            ids=ids,
            chronological=True,
        )
        return messages

    def messages_for_analysis(
        self,
        import_id: str,
        *,
        count: int,
        ids: Sequence[int] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        messages, total = self.list_messages(
            import_id,
            limit=count,
            ids=ids,
            chronological=False,
        )
        messages.reverse()
        return messages, total

    def create_analysis(
        self,
        *,
        import_id: str,
        profile_id: str | None,
        model: str,
        system_prompt: str,
        instruction: str,
        options: dict[str, Any],
        message_count: int,
        request_chars: int,
        included_count: int,
        truncated: bool,
        result: str,
        usage: dict[str, Any] | None,
        workflow_run_id: str | None = None,
        structured_result: dict[str, Any] | None = None,
        project_id: str | None = None,
    ) -> str:
        analysis_id = str(uuid4())
        if project_id is None:
            with self.connect() as connection:
                import_row = connection.execute(
                    "SELECT project_id FROM imports WHERE id = ?",
                    (import_id,),
                ).fetchone()
            project_id = (
                import_row["project_id"]
                if import_row and import_row["project_id"]
                else self.get_active_project_id()
            )
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO analyses (
                    id, project_id, import_id, profile_id, model, system_prompt, instruction,
                    options_json, message_count, request_chars, included_count,
                    truncated, result, usage_json, created_at, workflow_run_id,
                    structured_result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    analysis_id,
                    project_id,
                    import_id,
                    profile_id,
                    model,
                    system_prompt,
                    instruction,
                    json.dumps(options, ensure_ascii=False),
                    message_count,
                    request_chars,
                    included_count,
                    int(truncated),
                    result,
                    json.dumps(usage, ensure_ascii=False) if usage else None,
                    utc_now(),
                    workflow_run_id,
                    (
                        json.dumps(structured_result, ensure_ascii=False)
                        if structured_result is not None
                        else None
                    ),
                ),
            )
        return analysis_id

    def get_analysis(
        self,
        analysis_id: str,
        project_id: str | None = None,
    ) -> dict[str, Any] | None:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM analyses WHERE id = ? AND project_id = ?",
                (analysis_id, project_id),
            ).fetchone()
        return self._analysis_row(row) if row else None

    def list_analyses(
        self,
        import_id: str | None = None,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        project_id = project_id or self.get_active_project_id()
        query = "SELECT * FROM analyses WHERE project_id = ?"
        params: list[Any] = [project_id]
        if import_id:
            query += " AND import_id = ?"
            params.append(import_id)
        query += " ORDER BY created_at DESC"
        with self.connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._analysis_row(row) for row in rows]

    def replace_intelligence_findings(
        self,
        *,
        analysis_id: str,
        workflow_run_id: str | None,
        import_id: str,
        profile_id: str | None,
        profile_version_id: str | None,
        structured_result: dict[str, Any] | None,
    ) -> int:
        with self.connect() as connection:
            connection.execute(
                "DELETE FROM intelligence_findings WHERE analysis_id = ?",
                (analysis_id,),
            )
            return self._insert_intelligence_findings(
                connection,
                analysis_id=analysis_id,
                workflow_run_id=workflow_run_id,
                import_id=import_id,
                profile_id=profile_id,
                profile_version_id=profile_version_id,
                structured_result=structured_result,
            )

    def list_intelligence_findings(
        self,
        *,
        import_id: str | None = None,
        analysis_id: str | None = None,
        workflow_run_id: str | None = None,
        schema_id: str | None = None,
        finding_type: str | None = None,
        min_confidence: float | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
        project_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        project_id = project_id or self.get_active_project_id()
        clauses = ["f.project_id = ?"]
        params: list[Any] = [project_id]
        if import_id:
            clauses.append("f.import_id = ?")
            params.append(import_id)
        if analysis_id:
            clauses.append("f.analysis_id = ?")
            params.append(analysis_id)
        if workflow_run_id:
            clauses.append("f.workflow_run_id = ?")
            params.append(workflow_run_id)
        if schema_id:
            clauses.append("f.schema_id = ?")
            params.append(schema_id)
        if finding_type:
            clauses.append("f.finding_type = ?")
            params.append(finding_type)
        if min_confidence is not None:
            clauses.append("f.confidence >= ?")
            params.append(min_confidence)
        if search:
            clauses.append(
                "(f.title LIKE ? OR f.summary LIKE ? OR "
                "f.entities_json LIKE ? OR f.tags_json LIKE ?)"
            )
            pattern = f"%{search}%"
            params.extend([pattern, pattern, pattern, pattern])
        where = " AND ".join(clauses)
        with self.connect() as connection:
            total = connection.execute(
                f"""
                SELECT COUNT(*)
                FROM intelligence_findings f
                WHERE {where}
                """,
                params,
            ).fetchone()[0]
            rows = connection.execute(
                f"""
                SELECT f.*, i.chat_title AS import_title,
                       a.model, a.created_at AS analysis_created_at,
                       p.name AS profile_name
                FROM intelligence_findings f
                JOIN imports i ON i.id = f.import_id
                JOIN analyses a ON a.id = f.analysis_id
                LEFT JOIN analysis_profiles p ON p.id = f.profile_id
                WHERE {where}
                ORDER BY f.created_at DESC, f.confidence DESC,
                         f.result_index, f.finding_index
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()
        return [self._intelligence_finding_row(row) for row in rows], total

    def intelligence_finding_facets(
        self,
        project_id: str | None = None,
    ) -> dict[str, list[str]]:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            schemas = connection.execute(
                """
                SELECT DISTINCT schema_id
                FROM intelligence_findings
                WHERE project_id = ?
                ORDER BY schema_id
                """,
                (project_id,),
            ).fetchall()
            types = connection.execute(
                """
                SELECT DISTINCT finding_type
                FROM intelligence_findings
                WHERE project_id = ?
                ORDER BY finding_type
                """,
                (project_id,),
            ).fetchall()
        return {
            "schema_ids": [row[0] for row in schemas],
            "finding_types": [row[0] for row in types],
        }

    def get_intelligence_finding(
        self,
        finding_id: str,
        project_id: str | None = None,
    ) -> dict[str, Any] | None:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT f.*, i.chat_title AS import_title,
                       a.model, a.created_at AS analysis_created_at,
                       p.name AS profile_name
                FROM intelligence_findings f
                JOIN imports i ON i.id = f.import_id
                JOIN analyses a ON a.id = f.analysis_id
                LEFT JOIN analysis_profiles p ON p.id = f.profile_id
                WHERE f.id = ? AND f.project_id = ?
                """,
                (finding_id, project_id),
            ).fetchone()
        return self._intelligence_finding_row(row) if row else None

    def intelligence_finding_sources(
        self,
        finding_id: str,
    ) -> list[dict[str, Any]] | None:
        finding = self.get_intelligence_finding(finding_id)
        if not finding:
            return None
        message_ids = []
        for reference in finding["source_refs"]:
            if not reference.startswith("msg:"):
                continue
            try:
                message_ids.append(int(reference.removeprefix("msg:")))
            except ValueError:
                continue
        if not message_ids:
            return []
        placeholders = ",".join("?" for _ in message_ids)
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM messages
                WHERE import_id = ? AND id IN ({placeholders})
                """,
                [finding["import_id"], *message_ids],
            ).fetchall()
        by_id = {row["id"]: self._message_row(row) for row in rows}
        return [by_id[item] for item in message_ids if item in by_id]

    def _backfill_intelligence_findings(
        self,
        connection: sqlite3.Connection,
    ) -> None:
        rows = connection.execute(
            """
            SELECT a.*
            FROM analyses a
            WHERE a.structured_result_json IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM intelligence_findings f
                  WHERE f.analysis_id = a.id
              )
            """
        ).fetchall()
        for row in rows:
            try:
                structured_result = json.loads(row["structured_result_json"])
            except (TypeError, json.JSONDecodeError):
                continue
            self._insert_intelligence_findings(
                connection,
                analysis_id=row["id"],
                workflow_run_id=row["workflow_run_id"],
                import_id=row["import_id"],
                profile_id=row["profile_id"],
                profile_version_id=None,
                structured_result=structured_result,
            )

    @staticmethod
    def _insert_intelligence_findings(
        connection: sqlite3.Connection,
        *,
        analysis_id: str,
        workflow_run_id: str | None,
        import_id: str,
        profile_id: str | None,
        profile_version_id: str | None,
        structured_result: dict[str, Any] | None,
    ) -> int:
        if not structured_result:
            return 0
        import_row = connection.execute(
            "SELECT project_id FROM imports WHERE id = ?",
            (import_id,),
        ).fetchone()
        project_id = (
            import_row["project_id"]
            if import_row and import_row["project_id"]
            else DEFAULT_PROJECT_ID
        )
        results = structured_result.get("results") or []
        inserted = 0
        common_keys = {
            "type",
            "title",
            "summary",
            "source_refs",
            "entities",
            "event_time",
            "confidence",
            "evidence_type",
            "tags",
        }
        for result_index, result in enumerate(results):
            schema_id = result.get("schema_id")
            if not schema_id:
                schema_id = (
                    "insight.v1"
                    if profile_id == "builtin-profile-insight-synthesizer"
                    else "telegram_analysis.v1"
                )
            validation = result.get("profile_validation")
            for finding_index, finding in enumerate(
                result.get("findings") or []
            ):
                details = {
                    key: value
                    for key, value in finding.items()
                    if key not in common_keys
                }
                connection.execute(
                    """
                    INSERT OR IGNORE INTO intelligence_findings (
                        id, project_id, analysis_id, workflow_run_id, import_id,
                        profile_id, profile_version_id, schema_id,
                        result_index, finding_index, finding_type,
                        title, summary, source_refs_json, entities_json,
                        event_time, confidence, evidence_type, tags_json,
                        details_json, validation_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                              ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid4()),
                        project_id,
                        analysis_id,
                        workflow_run_id,
                        import_id,
                        profile_id,
                        profile_version_id,
                        schema_id,
                        result_index,
                        finding_index,
                        finding.get("type") or "unknown",
                        finding.get("title") or "Без назви",
                        finding.get("summary") or "",
                        json.dumps(
                            finding.get("source_refs") or [],
                            ensure_ascii=False,
                        ),
                        json.dumps(
                            finding.get("entities") or [],
                            ensure_ascii=False,
                        ),
                        finding.get("event_time"),
                        float(finding.get("confidence") or 0),
                        finding.get("evidence_type") or "reported_claim",
                        json.dumps(
                            finding.get("tags") or [],
                            ensure_ascii=False,
                        ),
                        json.dumps(details, ensure_ascii=False),
                        (
                            json.dumps(validation, ensure_ascii=False)
                            if validation
                            else None
                        ),
                        utc_now(),
                    ),
                )
                inserted += 1
        return inserted

    def create_profile(self, payload: dict[str, Any]) -> str:
        profile_id = str(uuid4())
        version_id = str(uuid4())
        now = utc_now()
        definition = legacy_payload_to_definition(payload)
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO analysis_profiles (
                    id, name, model, system_prompt, instruction, options_json,
                    limit_messages, message_count, limit_chars, max_input_chars,
                    temperature, max_tokens,
                    created_at, updated_at, slug, description, category,
                    is_builtin, is_archived, current_version_id, output_mode,
                    evidence_rules, relevance_rules
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                          0, 0, ?, ?, ?, ?)
                """,
                (
                    profile_id,
                    payload["name"].strip(),
                    payload["model"],
                    payload["system_prompt"],
                    payload["instruction"],
                    json.dumps(payload["options"], ensure_ascii=False),
                    int(payload.get("limit_messages", True)),
                    payload["message_count"],
                    int(payload.get("limit_chars", True)),
                    payload["max_input_chars"],
                    payload["temperature"],
                    payload["max_tokens"],
                    now,
                    now,
                    f"user-{profile_id}",
                    payload.get("description", "").strip(),
                    payload.get("category", "custom").strip(),
                    version_id,
                    payload.get("output_mode", "structured"),
                    payload.get("evidence_rules", ""),
                    payload.get("relevance_rules", ""),
                ),
            )
            connection.execute(
                """
                INSERT INTO analysis_profile_versions (
                    id, profile_id, version, definition_json, created_at
                ) VALUES (?, ?, 1, ?, ?)
                """,
                (
                    version_id,
                    profile_id,
                    json.dumps(definition, ensure_ascii=False),
                    now,
                ),
            )
        return profile_id

    def update_profile(self, profile_id: str, payload: dict[str, Any]) -> bool:
        with self.connect() as connection:
            current = connection.execute(
                "SELECT is_builtin FROM analysis_profiles WHERE id = ?",
                (profile_id,),
            ).fetchone()
            if not current or current["is_builtin"]:
                return False
            next_version = connection.execute(
                """
                SELECT COALESCE(MAX(version), 0) + 1
                FROM analysis_profile_versions
                WHERE profile_id = ?
                """,
                (profile_id,),
            ).fetchone()[0]
            version_id = str(uuid4())
            now = utc_now()
            cursor = connection.execute(
                """
                UPDATE analysis_profiles SET
                    name = ?, model = ?, system_prompt = ?, instruction = ?,
                    options_json = ?, limit_messages = ?, message_count = ?,
                    limit_chars = ?, max_input_chars = ?, temperature = ?,
                    max_tokens = ?, updated_at = ?,
                    description = ?, category = ?, current_version_id = ?,
                    output_mode = ?, evidence_rules = ?, relevance_rules = ?
                WHERE id = ?
                """,
                (
                    payload["name"].strip(),
                    payload["model"],
                    payload["system_prompt"],
                    payload["instruction"],
                    json.dumps(payload["options"], ensure_ascii=False),
                    int(payload.get("limit_messages", True)),
                    payload["message_count"],
                    int(payload.get("limit_chars", True)),
                    payload["max_input_chars"],
                    payload["temperature"],
                    payload["max_tokens"],
                    now,
                    payload.get("description", "").strip(),
                    payload.get("category", "custom").strip(),
                    version_id,
                    payload.get("output_mode", "structured"),
                    payload.get("evidence_rules", ""),
                    payload.get("relevance_rules", ""),
                    profile_id,
                ),
            )
            if cursor.rowcount:
                connection.execute(
                    """
                    INSERT INTO analysis_profile_versions (
                        id, profile_id, version, definition_json, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        version_id,
                        profile_id,
                        next_version,
                        json.dumps(
                            legacy_payload_to_definition(payload),
                            ensure_ascii=False,
                        ),
                        now,
                    ),
                )
        return cursor.rowcount > 0

    def list_profiles(self, include_archived: bool = False) -> list[dict[str, Any]]:
        where = "" if include_archived else "WHERE p.is_archived = 0"
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT p.*, v.definition_json AS current_definition_json
                FROM analysis_profiles p
                LEFT JOIN analysis_profile_versions v
                  ON v.id = p.current_version_id
                {where}
                ORDER BY p.is_builtin DESC, p.category COLLATE NOCASE,
                         p.name COLLATE NOCASE
                """
            ).fetchall()
        return [self._profile_row(row) for row in rows]

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT p.*, v.definition_json AS current_definition_json
                FROM analysis_profiles p
                LEFT JOIN analysis_profile_versions v
                  ON v.id = p.current_version_id
                WHERE p.id = ?
                """,
                (profile_id,),
            ).fetchone()
        return self._profile_row(row) if row else None

    def delete_profile(self, profile_id: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE analysis_profiles
                SET is_archived = 1, updated_at = ?
                WHERE id = ? AND is_builtin = 0
                """,
                (utc_now(), profile_id),
            )
        return cursor.rowcount > 0

    def duplicate_profile(self, profile_id: str, name: str | None = None) -> str | None:
        profile = self.get_profile(profile_id)
        if not profile:
            return None
        payload = {
            key: profile[key]
            for key in (
                "model",
                "system_prompt",
                "instruction",
                "options",
                "limit_messages",
                "message_count",
                "limit_chars",
                "max_input_chars",
                "temperature",
                "max_tokens",
                "output_mode",
                "evidence_rules",
                "relevance_rules",
                "role",
                "input_kind",
                "output_kind",
                "output_schema_id",
            )
        }
        payload.update(
            {
                "name": (name or f"{profile['name']} — копія").strip(),
                "description": profile.get("description", ""),
                "category": profile.get("category", "custom"),
            }
        )
        return self.create_profile(payload)

    def list_profile_versions(self, profile_id: str) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM analysis_profile_versions
                WHERE profile_id = ?
                ORDER BY version DESC
                """,
                (profile_id,),
            ).fetchall()
        return [self._profile_version_row(row) for row in rows]

    def get_profile_version(
        self,
        *,
        version_id: str | None = None,
        profile_id: str | None = None,
    ) -> dict[str, Any] | None:
        if not version_id and not profile_id:
            raise ValueError("Потрібен version_id або profile_id")
        with self.connect() as connection:
            if version_id:
                row = connection.execute(
                    "SELECT * FROM analysis_profile_versions WHERE id = ?",
                    (version_id,),
                ).fetchone()
            else:
                row = connection.execute(
                    """
                    SELECT v.* FROM analysis_profile_versions v
                    JOIN analysis_profiles p ON p.current_version_id = v.id
                    WHERE p.id = ?
                    """,
                    (profile_id,),
                ).fetchone()
        return self._profile_version_row(row) if row else None

    def create_workflow(
        self,
        *,
        name: str,
        description: str,
        definition: dict[str, Any],
        layout: dict[str, Any],
        project_id: str | None = None,
    ) -> str:
        workflow_id = str(uuid4())
        version_id = str(uuid4())
        now = utc_now()
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO workflows (
                    id, project_id, slug, name, description, is_builtin, is_archived,
                    current_version_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
                """,
                (
                    workflow_id,
                    project_id,
                    f"user-{workflow_id}",
                    name.strip(),
                    description.strip(),
                    version_id,
                    now,
                    now,
                ),
            )
            connection.execute(
                """
                INSERT INTO workflow_versions (
                    id, workflow_id, version, definition_json, layout_json,
                    created_at
                ) VALUES (?, ?, 1, ?, ?, ?)
                """,
                (
                    version_id,
                    workflow_id,
                    json.dumps(definition, ensure_ascii=False),
                    json.dumps(layout, ensure_ascii=False),
                    now,
                ),
            )
        return workflow_id

    def update_workflow(
        self,
        workflow_id: str,
        *,
        name: str,
        description: str,
        definition: dict[str, Any],
        layout: dict[str, Any],
    ) -> bool:
        with self.connect() as connection:
            workflow = connection.execute(
                "SELECT is_builtin FROM workflows WHERE id = ?",
                (workflow_id,),
            ).fetchone()
            if not workflow or workflow["is_builtin"]:
                return False
            version = connection.execute(
                """
                SELECT COALESCE(MAX(version), 0) + 1
                FROM workflow_versions WHERE workflow_id = ?
                """,
                (workflow_id,),
            ).fetchone()[0]
            version_id = str(uuid4())
            now = utc_now()
            connection.execute(
                """
                INSERT INTO workflow_versions (
                    id, workflow_id, version, definition_json, layout_json,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    version_id,
                    workflow_id,
                    version,
                    json.dumps(definition, ensure_ascii=False),
                    json.dumps(layout, ensure_ascii=False),
                    now,
                ),
            )
            cursor = connection.execute(
                """
                UPDATE workflows
                SET name = ?, description = ?, current_version_id = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (name.strip(), description.strip(), version_id, now, workflow_id),
            )
        return cursor.rowcount > 0

    def duplicate_workflow(
        self,
        workflow_id: str,
        *,
        name: str | None = None,
        project_id: str | None = None,
    ) -> str | None:
        workflow = self.get_workflow(workflow_id)
        if not workflow:
            return None
        return self.create_workflow(
            name=(name or f"{workflow['name']} — копія"),
            description=workflow["description"],
            definition=workflow["definition"],
            layout=workflow["layout"],
            project_id=project_id,
        )

    def list_workflows(
        self,
        include_archived: bool = False,
        project_id: str | None = None,
    ) -> list[dict[str, Any]]:
        project_id = project_id or self.get_active_project_id()
        clauses = ["(w.is_builtin = 1 OR w.project_id = ?)"]
        if not include_archived:
            clauses.append("w.is_archived = 0")
        where = "WHERE " + " AND ".join(clauses)
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT w.*, v.version, v.definition_json, v.layout_json
                FROM workflows w
                JOIN workflow_versions v ON v.id = w.current_version_id
                {where}
                ORDER BY w.is_builtin DESC, w.name COLLATE NOCASE
                """,
                (project_id,),
            ).fetchall()
        return [self._workflow_row(row) for row in rows]

    def get_workflow(
        self,
        workflow_id: str,
        project_id: str | None = None,
    ) -> dict[str, Any] | None:
        project_clause = ""
        params: list[Any] = [workflow_id]
        if project_id:
            project_clause = "AND (w.is_builtin = 1 OR w.project_id = ?)"
            params.append(project_id)
        with self.connect() as connection:
            row = connection.execute(
                f"""
                SELECT w.*, v.version, v.definition_json, v.layout_json
                FROM workflows w
                JOIN workflow_versions v ON v.id = w.current_version_id
                WHERE w.id = ?
                {project_clause}
                """,
                params,
            ).fetchone()
        return self._workflow_row(row) if row else None

    def get_workflow_version(self, version_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT v.*, w.name, w.description, w.is_builtin
                FROM workflow_versions v
                JOIN workflows w ON w.id = v.workflow_id
                WHERE v.id = ?
                """,
                (version_id,),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["definition"] = json.loads(item.pop("definition_json"))
        item["layout"] = json.loads(item.pop("layout_json"))
        item["is_builtin"] = bool(item["is_builtin"])
        return item

    def archive_workflow(self, workflow_id: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE workflows
                SET is_archived = 1, updated_at = ?
                WHERE id = ? AND is_builtin = 0
                """,
                (utc_now(), workflow_id),
            )
        return cursor.rowcount > 0

    def create_workflow_run(
        self,
        *,
        workflow_version_id: str,
        import_id: str,
        definition_snapshot: dict[str, Any],
        input_payload: dict[str, Any],
        estimated_tokens: int,
        estimated_cost_low: float | None = None,
        estimated_cost_high: float | None = None,
        retry_of_run_id: str | None = None,
        project_id: str | None = None,
    ) -> str:
        run_id = str(uuid4())
        if project_id is None:
            with self.connect() as connection:
                import_row = connection.execute(
                    "SELECT project_id FROM imports WHERE id = ?",
                    (import_id,),
                ).fetchone()
            project_id = (
                import_row["project_id"]
                if import_row and import_row["project_id"]
                else self.get_active_project_id()
            )
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO workflow_runs (
                    id, project_id, workflow_version_id, import_id, status,
                    definition_snapshot_json, input_json, estimated_tokens,
                    estimated_cost_low, estimated_cost_high, retry_of_run_id,
                    created_at
                ) VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    project_id,
                    workflow_version_id,
                    import_id,
                    json.dumps(definition_snapshot, ensure_ascii=False),
                    json.dumps(input_payload, ensure_ascii=False),
                    estimated_tokens,
                    estimated_cost_low,
                    estimated_cost_high,
                    retry_of_run_id,
                    utc_now(),
                ),
            )
        return run_id

    def update_workflow_run(
        self,
        run_id: str,
        *,
        status: str,
        error: str | None = None,
        result_analysis_id: str | None = None,
        actual_cost: float | None = None,
    ) -> None:
        now = utc_now()
        started_at = now if status == "running" else None
        finished_at = now if status in {"completed", "failed", "interrupted"} else None
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE workflow_runs
                SET status = ?,
                    error = ?,
                    result_analysis_id = COALESCE(?, result_analysis_id),
                    actual_cost = COALESCE(?, actual_cost),
                    started_at = COALESCE(started_at, ?),
                    finished_at = COALESCE(?, finished_at)
                WHERE id = ?
                """,
                (
                    status,
                    error,
                    result_analysis_id,
                    actual_cost,
                    started_at,
                    finished_at,
                    run_id,
                ),
            )

    def get_workflow_run(
        self,
        run_id: str,
        project_id: str | None = None,
    ) -> dict[str, Any] | None:
        project_clause = ""
        params: list[Any] = [run_id]
        if project_id:
            project_clause = "AND r.project_id = ?"
            params.append(project_id)
        with self.connect() as connection:
            row = connection.execute(
                f"""
                SELECT r.*, w.name AS workflow_name,
                       i.chat_title AS import_title
                FROM workflow_runs r
                JOIN workflow_versions v ON v.id = r.workflow_version_id
                JOIN workflows w ON w.id = v.workflow_id
                JOIN imports i ON i.id = r.import_id
                WHERE r.id = ?
                {project_clause}
                """,
                params,
            ).fetchone()
            nodes = connection.execute(
                """
                SELECT * FROM node_runs
                WHERE workflow_run_id = ?
                ORDER BY COALESCE(started_at, '')
                """,
                (run_id,),
            ).fetchall()
        if not row:
            return None
        item = self._workflow_run_row(row)
        item["nodes"] = [self._node_run_row(node) for node in nodes]
        return item

    def list_workflow_runs(
        self,
        limit: int = 50,
        offset: int = 0,
        project_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        project_id = project_id or self.get_active_project_id()
        with self.connect() as connection:
            total = connection.execute(
                "SELECT COUNT(*) FROM workflow_runs WHERE project_id = ?",
                (project_id,),
            ).fetchone()[0]
            rows = connection.execute(
                """
                SELECT r.*, w.name AS workflow_name,
                       i.chat_title AS import_title,
                       COUNT(n.id) AS node_count,
                       SUM(CASE WHEN n.status = 'completed' THEN 1 ELSE 0 END)
                           AS completed_node_count
                FROM workflow_runs r
                JOIN workflow_versions v ON v.id = r.workflow_version_id
                JOIN workflows w ON w.id = v.workflow_id
                JOIN imports i ON i.id = r.import_id
                LEFT JOIN node_runs n ON n.workflow_run_id = r.id
                WHERE r.project_id = ?
                GROUP BY r.id
                ORDER BY r.created_at DESC
                LIMIT ? OFFSET ?
                """,
                (project_id, limit, offset),
            ).fetchall()
        return [self._workflow_run_row(row) for row in rows], total

    def create_node_run(
        self,
        *,
        workflow_run_id: str,
        node_id: str,
        node_type: str,
        cache_key: str,
    ) -> str:
        node_run_id = str(uuid4())
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO node_runs (
                    id, workflow_run_id, node_id, node_type, status,
                    cache_key, started_at
                ) VALUES (?, ?, ?, ?, 'running', ?, ?)
                """,
                (
                    node_run_id,
                    workflow_run_id,
                    node_id,
                    node_type,
                    cache_key,
                    utc_now(),
                ),
            )
        return node_run_id

    def finish_node_run(
        self,
        node_run_id: str,
        *,
        status: str,
        input_artifact_ids: list[str],
        output_artifact_ids: list[str],
        metrics: dict[str, Any],
        cache_hit: bool = False,
        error: str | None = None,
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE node_runs SET
                    status = ?, cache_hit = ?, input_artifact_ids_json = ?,
                    output_artifact_ids_json = ?, metrics_json = ?, error = ?,
                    finished_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    int(cache_hit),
                    json.dumps(input_artifact_ids),
                    json.dumps(output_artifact_ids),
                    json.dumps(metrics, ensure_ascii=False),
                    error,
                    utc_now(),
                    node_run_id,
                ),
            )

    def create_artifact(
        self,
        *,
        workflow_run_id: str,
        node_run_id: str,
        kind: str,
        payload: dict[str, Any],
        provenance: dict[str, Any],
        content_hash: str,
    ) -> str:
        artifact_id = str(uuid4())
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO artifacts (
                    id, workflow_run_id, node_run_id, kind, schema_version,
                    payload_json, provenance_json, content_hash, created_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)
                """,
                (
                    artifact_id,
                    workflow_run_id,
                    node_run_id,
                    kind,
                    json.dumps(payload, ensure_ascii=False),
                    json.dumps(provenance, ensure_ascii=False),
                    content_hash,
                    utc_now(),
                ),
            )
        return artifact_id

    def get_artifact(self, artifact_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM artifacts WHERE id = ?",
                (artifact_id,),
            ).fetchone()
        return self._artifact_row(row) if row else None

    def get_cached_node(self, cache_key: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM node_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["payload"] = json.loads(item.pop("payload_json"))
        item["metrics"] = json.loads(item.pop("metrics_json"))
        return item

    def save_node_cache(
        self,
        *,
        cache_key: str,
        artifact_kind: str,
        payload: dict[str, Any],
        metrics: dict[str, Any],
    ) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO node_cache (
                    cache_key, artifact_kind, schema_version, payload_json,
                    metrics_json, created_at
                ) VALUES (?, ?, 1, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    artifact_kind = excluded.artifact_kind,
                    payload_json = excluded.payload_json,
                    metrics_json = excluded.metrics_json,
                    created_at = excluded.created_at
                """,
                (
                    cache_key,
                    artifact_kind,
                    json.dumps(payload, ensure_ascii=False),
                    json.dumps(metrics, ensure_ascii=False),
                    utc_now(),
                ),
            )

    @staticmethod
    def _import_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["filters"] = json.loads(item.pop("filters_json"))
        return item

    @staticmethod
    def _message_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["has_media"] = bool(item["has_media"])
        item["raw"] = json.loads(item.pop("raw_json"))
        return item

    @staticmethod
    def _analysis_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["options"] = json.loads(item.pop("options_json"))
        item["usage"] = json.loads(item.pop("usage_json")) if item["usage_json"] else None
        item.pop("usage_json", None)
        item["structured_result"] = (
            json.loads(item.pop("structured_result_json"))
            if item.get("structured_result_json")
            else None
        )
        item.pop("structured_result_json", None)
        item["truncated"] = bool(item["truncated"])
        return item

    @staticmethod
    def _profile_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        definition_json = item.pop("current_definition_json", None)
        definition = json.loads(definition_json) if definition_json else {}
        contract = definition.get("contract") or {}
        item["role"] = contract.get("role", "extractor")
        item["input_kind"] = contract.get(
            "input_kind",
            "message_collection",
        )
        item["output_kind"] = contract.get(
            "output_kind",
            "analysis_collection",
        )
        item["output_schema_id"] = contract.get(
            "output_schema_id",
            "telegram_analysis.v1",
        )
        item["options"] = json.loads(item.pop("options_json"))
        item["is_builtin"] = bool(item.get("is_builtin"))
        item["is_archived"] = bool(item.get("is_archived"))
        item["limit_messages"] = bool(item.get("limit_messages", 1))
        item["limit_chars"] = bool(item.get("limit_chars", 1))
        return item

    @staticmethod
    def _profile_version_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["definition"] = json.loads(item.pop("definition_json"))
        return item

    @staticmethod
    def _workflow_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["definition"] = json.loads(item.pop("definition_json"))
        item["layout"] = json.loads(item.pop("layout_json"))
        item["is_builtin"] = bool(item["is_builtin"])
        item["is_archived"] = bool(item["is_archived"])
        return item

    @staticmethod
    def _workflow_run_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["definition_snapshot"] = json.loads(
            item.pop("definition_snapshot_json")
        )
        item["input"] = json.loads(item.pop("input_json"))
        return item

    @staticmethod
    def _node_run_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["input_artifact_ids"] = json.loads(
            item.pop("input_artifact_ids_json")
        )
        item["output_artifact_ids"] = json.loads(
            item.pop("output_artifact_ids_json")
        )
        item["metrics"] = json.loads(item.pop("metrics_json"))
        item["cache_hit"] = bool(item["cache_hit"])
        return item

    @staticmethod
    def _artifact_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["payload"] = json.loads(item.pop("payload_json"))
        item["provenance"] = json.loads(item.pop("provenance_json"))
        return item

    @staticmethod
    def _intelligence_finding_row(
        row: sqlite3.Row,
    ) -> dict[str, Any]:
        item = dict(row)
        item["source_refs"] = json.loads(item.pop("source_refs_json"))
        item["entities"] = json.loads(item.pop("entities_json"))
        item["tags"] = json.loads(item.pop("tags_json"))
        item["details"] = json.loads(item.pop("details_json"))
        item["validation"] = (
            json.loads(item.pop("validation_json"))
            if item.get("validation_json")
            else None
        )
        item.pop("validation_json", None)
        return item
