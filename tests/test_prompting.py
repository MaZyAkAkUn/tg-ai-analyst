from app.models import AnalysisInput, PromptOptions
from app.prompting import build_analysis_prompt, format_message


def message(index: int, text: str) -> dict:
    return {
        "telegram_message_id": index,
        "date": f"2026-01-01T0{index}:00:00+00:00",
        "sender_id": index,
        "sender_name": f"User {index}",
        "sender_username": f"user{index}",
        "text": text,
        "views": 5,
        "forwards": 1,
        "reply_to_message_id": None,
        "has_media": False,
    }


def test_message_format_respects_metadata_options() -> None:
    rendered = format_message(
        message(1, "Hello"),
        PromptOptions(
            include_message_id=True,
            include_engagement=True,
        ),
    )
    assert "id=1" in rendered
    assert "sender=User 1 (@user1) [user_id=1]" in rendered
    assert "views=5" in rendered
    assert "Hello" in rendered


def test_prompt_budget_prefers_recent_complete_messages() -> None:
    items = [
        message(1, "OLD " * 30),
        message(2, "MIDDLE " * 30),
        message(3, "NEW " * 30),
    ]
    prompt, count, truncated = build_analysis_prompt(
        instruction="Summarize",
        messages=items,
        options=PromptOptions(include_sender=False, include_date=False),
        max_chars=430,
    )
    assert truncated
    assert count >= 1
    assert "NEW" in prompt
    assert "OLD" not in prompt
    assert len(prompt) <= 430


def test_prompt_can_run_without_character_limit() -> None:
    items = [
        message(1, "OLD " * 30),
        message(2, "NEW " * 30),
    ]
    prompt, count, truncated = build_analysis_prompt(
        instruction="Summarize",
        messages=items,
        options=PromptOptions(include_sender=False, include_date=False),
        max_chars=None,
    )
    assert count == 2
    assert not truncated
    assert "OLD" in prompt
    assert "NEW" in prompt


def test_disabled_character_limit_does_not_validate_stale_field_value() -> None:
    payload = AnalysisInput(
        import_id="import-1",
        model="test/model",
        instruction="Analyze",
        limit_chars=False,
        max_input_chars=40,
    )

    assert payload.limit_chars is False
    assert payload.max_input_chars == 40


def test_prompt_token_budget_truncates_corpus_without_character_limit() -> None:
    items = [
        message(1, "OLD " * 200),
        message(2, "NEW " * 200),
    ]
    prompt, count, truncated = build_analysis_prompt(
        instruction="Summarize",
        messages=items,
        options=PromptOptions(include_sender=False, include_date=False),
        max_chars=None,
        max_tokens=120,
    )

    assert truncated
    assert count == 1
    assert "source_ref=msg:2" in prompt
    assert "source_ref=msg:1" not in prompt
