from unittest.mock import Mock

import pytest

from app.document_parser import parse_document_text
from app.schemas import ContractAnalysis


@pytest.fixture(autouse=True)
def cache(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "llm"))
    monkeypatch.setenv("LLM_DOCUMENT_CHUNK_CHARS", "1000")


def response(text="Recognized terms"):
    return ContractAnalysis.model_validate({"clauses": [{
        "id": "c1", "header": "Terms", "text": text, "page_number": 1,
    }]})


def test_empty_response_is_retried():
    generate = Mock(side_effect=[ContractAnalysis(clauses=[]), response()])
    result = parse_document_text("--- PDF PAGE 73 ---\nTable with prices", "prompt", generate)
    assert generate.call_count == 2
    assert result[0]["text"] == "Recognized terms"


def test_repeated_empty_response_preserves_each_page_and_review_flag():
    generate = Mock(return_value=ContractAnalysis(clauses=[]))
    text = "--- PDF PAGE 73 ---\nTable: 100 | 200\n\n--- PDF PAGE 74 ---\nSchedule 300"
    result = parse_document_text(text, "prompt", generate)
    assert [entry["page_number"] for entry in result] == [73, 74]
    assert all(entry["extraction_status"] == "ocr_only" for entry in result)
    assert result[0]["text"] == "Table: 100 | 200"
    assert result[1]["text"] == "Schedule 300"
    # Cached fallback must retain its warning, too.
    assert parse_document_text(text, "prompt", Mock(side_effect=AssertionError("cached"))) == result


def test_resume_reuses_successful_parts_after_later_network_failure():
    text = "--- PDF PAGE 1 ---\n" + "a" * 700 + "\n--- PDF PAGE 2 ---\n" + "b" * 700
    generate = Mock(side_effect=[response("First page"), ValueError("Cannot reach the LLM service")])
    with pytest.raises(ValueError, match="Cannot reach"):
        parse_document_text(text, "prompt", generate)
    retry = Mock(return_value=response("Second page"))
    result = parse_document_text(text, "prompt", retry)
    assert retry.call_count == 1
    assert [entry["text"] for entry in result] == ["First page", "Second page"]
    assert len({entry["id"] for entry in result}) == 2


def test_changed_model_invalidates_cache(monkeypatch):
    text = "--- PDF PAGE 1 ---\nTerms"
    parse_document_text(text, "prompt", Mock(return_value=response()))
    monkeypatch.setenv("LLM_MODEL", "another-model")
    generate = Mock(return_value=response())
    parse_document_text(text, "prompt", generate)
    assert generate.call_count == 1


def test_truncated_output_retries_then_retains_source():
    generate = Mock(side_effect=ValueError("LLM output was truncated."))
    result = parse_document_text("--- PDF PAGE 1 ---\nUnreadable table", "prompt", generate)
    assert generate.call_count == 2
    assert result[0]["extraction_status"] == "ocr_only"
