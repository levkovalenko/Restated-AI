import json
from unittest.mock import Mock, patch

import pytest

from app.amendment_parser import ChangeLog, clause_batches, compare_amendment
from app.gemini_parser import extract_amendment_metadata
from app.schemas import AmendmentMetadata


@pytest.fixture(autouse=True)
def settings(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "changes"))
    monkeypatch.setenv("LLM_AMENDMENT_CONTEXT_CHARS", "1000")
    monkeypatch.setenv("LLM_DOCUMENT_CHUNK_CHARS", "1000")


def test_batches_preserve_full_russian_text_and_all_ids():
    clauses = [{"id": str(i), "header": "Условия", "text": "Оплата " * 100} for i in range(4)]
    batches = clause_batches(clauses, 1000)
    assert len(batches) == 4
    assert [entry for batch in batches for entry in batch] == clauses


def test_compare_processes_all_batches_without_escaping_russian_and_resumes():
    clauses = [{"id": str(i), "header": "Оплата", "text": "Условия " * 100} for i in range(3)]
    generate = Mock(return_value=ChangeLog(changes=[]))
    assert compare_amendment(clauses, "--- PDF PAGE 1 ---\nПоправки", "prompt", generate) == []
    assert generate.call_count == 3
    for call in generate.call_args_list:
        assert "Условия" in call.kwargs["contents"][0]
        assert r"\u" not in call.kwargs["contents"][0]
    assert compare_amendment(clauses, "--- PDF PAGE 1 ---\nПоправки", "prompt", Mock(side_effect=AssertionError("cached"))) == []


def test_invalid_target_is_rejected_before_application():
    result = ChangeLog.model_validate({"changes": [{"action": "DELETE", "target_clause_id": "other"}]})
    with pytest.raises(ValueError, match="outside"):
        compare_amendment([{"id": "c1", "text": "Terms"}], "--- PDF PAGE 1 ---\nDelete section", "prompt", Mock(return_value=result))


def test_metadata_only_sends_bounded_beginning_and_end():
    text = "START" + "x" * 50000 + "SIGNATURE"
    with patch("app.gemini_parser.extract_pdf_text", return_value=text), patch(
        "app.gemini_parser.generate_structured", return_value=AmendmentMetadata(title="Amendment", date="2026-01-01"),
    ) as generate:
        extract_amendment_metadata(b"pdf")
    sent = generate.call_args.kwargs["contents"][0]
    assert len(sent) < 24100
    assert sent.startswith("START") and sent.endswith("SIGNATURE")


def test_metadata_upstream_errors_are_not_hidden():
    with patch("app.gemini_parser.extract_pdf_text", return_value="text"), patch(
        "app.gemini_parser.generate_structured", side_effect=ValueError("LLM context limit"),
    ):
        with pytest.raises(ValueError, match="context"):
            extract_amendment_metadata(b"pdf")
