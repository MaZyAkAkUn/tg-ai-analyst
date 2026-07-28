from pathlib import Path
from uuid import uuid4

from app.db import Database


def test_import_message_and_analysis_lifecycle() -> None:
    database_path = Path.cwd() / f".test-database-{uuid4().hex}.sqlite3"
    db = Database(database_path)
    try:
        db.init()

        import_id = db.create_import(
            chat_input="@example",
            chat_id=123,
            chat_title="Example",
            requested_count=2,
            filters={"sender": None},
        )
        inserted = db.add_messages(
            import_id,
            [
                {
                    "telegram_message_id": 1,
                    "chat_id": 123,
                    "date": "2026-01-01T10:00:00+00:00",
                    "sender_id": 7,
                    "sender_name": "Alice",
                    "sender_username": "alice",
                    "text": "Hello",
                    "has_media": False,
                },
                {
                    "telegram_message_id": 2,
                    "chat_id": 123,
                    "date": "2026-01-01T11:00:00+00:00",
                    "sender_id": 8,
                    "sender_name": "Bob",
                    "text": "World",
                    "has_media": True,
                    "media_type": "MessageMediaPhoto",
                },
            ],
        )

        assert inserted == 2
        assert db.get_import(import_id)["imported_count"] == 2
        messages, total = db.list_messages(import_id, search="Ali")
        assert total == 1
        assert messages[0]["text"] == "Hello"
        analysis_messages, available = db.messages_for_analysis(
            import_id,
            count=1,
        )
        assert available == 2
        assert [item["text"] for item in analysis_messages] == ["World"]

        analysis_id = db.create_analysis(
            import_id=import_id,
            profile_id=None,
            model="test/model",
            system_prompt="System",
            instruction="Analyze",
            options={"include_text": True},
            message_count=2,
            request_chars=42,
            included_count=2,
            truncated=False,
            result="Done",
            usage={"total_tokens": 10},
        )
        analyses = db.list_analyses(import_id)
        assert analyses[0]["id"] == analysis_id
        assert analyses[0]["usage"]["total_tokens"] == 10

        db.save_settings(
            {
                "telegram_api_id": 12345,
                "telegram_api_hash": "secret-hash",
                "openrouter_api_key": "secret-key",
            }
        )
        assert db.get_settings()["openrouter_api_key"] == "secret-key"

        profile_id = db.create_profile(
            {
                "name": "Daily brief",
                "model": "test/model",
                "system_prompt": "System",
                "instruction": "Analyze",
                "options": {"include_text": True},
                "limit_messages": False,
                "message_count": 100,
                "limit_chars": False,
                "max_input_chars": 50_000,
                "temperature": 0.1,
                "max_tokens": 1_000,
            }
        )
        profile = db.get_profile(profile_id)
        assert profile["name"] == "Daily brief"
        assert profile["message_count"] == 100
        assert profile["limit_messages"] is False
        assert profile["limit_chars"] is False
        assert db.update_profile(
            profile_id,
            {
                **profile,
                "name": "Updated brief",
                "options": profile["options"],
            },
        )
        assert next(
            item for item in db.list_profiles() if item["id"] == profile_id
        )["name"] == "Updated brief"
        versions = db.list_profile_versions(profile_id)
        assert [item["version"] for item in versions] == [2, 1]
        assert db.delete_profile(profile_id)

        assert db.delete_import(import_id)
        assert db.get_import(import_id) is None
        assert db.list_analyses(import_id) == []
    finally:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(f"{database_path}{suffix}")
            if candidate.exists():
                candidate.unlink()


def test_projects_isolate_imports_workflows_analyses_and_paginate_runs() -> None:
    database_path = Path.cwd() / f".test-projects-{uuid4().hex}.sqlite3"
    db = Database(database_path)
    try:
        db.init()
        default_id = db.get_active_project_id()
        default_import = db.create_import(
            chat_input="@default",
            chat_id=100,
            chat_title="Default source",
            requested_count=1,
            filters={},
        )

        osint_id = db.create_project(
            name="OSINT",
            description="Isolated intelligence",
            color="#55aaff",
        )
        assert db.set_active_project(osint_id)
        osint_import = db.create_import(
            chat_input="@osint",
            chat_id=200,
            chat_title="OSINT source",
            chat_username="osint",
            chat_kind="channel",
            avatar_data_url="data:image/jpeg;base64,dGVzdA==",
            requested_count=1,
            filters={},
        )
        assert [item["id"] for item in db.list_imports()] == [osint_import]
        assert db.get_import(default_import) is None
        assert db.get_import(osint_import)["chat_username"] == "osint"

        workflow = db.get_workflow("builtin-workflow-general-analysis")
        assert workflow is not None
        for index in range(3):
            db.create_workflow_run(
                workflow_version_id=workflow["current_version_id"],
                import_id=osint_import,
                definition_snapshot=workflow["definition"],
                input_payload={"import_id": osint_import, "index": index},
                estimated_tokens=10,
            )
        first_page, total = db.list_workflow_runs(limit=2, offset=0)
        second_page, _ = db.list_workflow_runs(limit=2, offset=2)
        assert total == 3
        assert len(first_page) == 2
        assert len(second_page) == 1
        assert all(item["project_id"] == osint_id for item in first_page)

        assert db.set_active_project(default_id)
        assert [item["id"] for item in db.list_imports()] == [default_import]
        default_runs, default_total = db.list_workflow_runs()
        assert default_runs == []
        assert default_total == 0
    finally:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(f"{database_path}{suffix}")
            if candidate.exists():
                candidate.unlink()
