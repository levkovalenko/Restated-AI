"""External LLM requests are tested with a mock HTTP transport, without credentials."""

import io
import json

import httpx
import pytest
from pydantic import BaseModel
from reportlab.pdfgen import canvas

from app import llm
from app.gemini_parser import generate_change_log, parse_contract_with_gemini
from app.schemas import ChangeLogAction


class CheckResponse(BaseModel):
    ok: bool


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.example.com/gateway/")
    monkeypatch.setenv("LLM_ENDPOINT", "/v1/chat/completions")
    monkeypatch.setenv("LLM_MODEL", "my-deployed-model")
    monkeypatch.setenv("LLM_API_KEY", "test-secret")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("OCR_CACHE_DIR", "")
    monkeypatch.setenv("LLM_CACHE_DIR", "")
    requests = []
    real_client = httpx.Client

    def install(content, *, status=200, finish_reason="stop"):
        def handler(request):
            requests.append(request)
            return httpx.Response(status, json={"choices": [{
                "message": {"content": content}, "finish_reason": finish_reason,
            }]})

        monkeypatch.setattr(
            llm.httpx, "Client",
            lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
        )
        return requests

    return install


def make_pdf(text="Sample contract"):
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    if text:
        pdf.drawString(72, 720, text)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_external_url_auth_model_and_json_schema(api):
    requests = api('{"ok": true}')
    result = llm.generate_structured(
        contents=["Connection test"], system_instruction="Return JSON",
        response_schema=CheckResponse,
    )
    assert result.ok is True
    request = requests[0]
    assert str(request.url) == "https://llm.example.com/gateway/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-secret"
    payload = json.loads(request.content)
    assert payload["model"] == "my-deployed-model"
    assert payload["response_format"] == {"type": "json_object"}
    assert '"ok"' in payload["messages"][0]["content"]


def test_contract_pdf_is_sent_as_text_with_page_numbers(api):
    requests = api(json.dumps({"clauses": [{
        "id": "c1", "header": "1. Terms", "text": "Sample contract", "page_number": 1,
    }]}))
    clauses = parse_contract_with_gemini(make_pdf())
    assert clauses[0]["page_number"] == 1
    text = json.loads(requests[0].content)["messages"][1]["content"]
    assert "PDF PAGE 1" in text
    assert "Sample contract" in text
    assert "%PDF" not in text


def test_amendment_context_and_structured_changes(api):
    requests = api(json.dumps({"changes": [{
        "action": "REPLACE", "target_clause_id": "c1", "new_text": "New terms",
    }]}))
    changes = generate_change_log([{"id": "c1", "text": "Old terms"}], make_pdf("New terms"))
    assert changes[0].action == ChangeLogAction.REPLACE
    text = json.loads(requests[0].content)["messages"][1]["content"]
    assert "Old terms" in text and "New terms" in text


def test_large_document_is_split_without_losing_page_numbers_or_duplicate_ids(api, monkeypatch):
    import app.gemini_parser as parser

    monkeypatch.setenv("LLM_DOCUMENT_CHUNK_CHARS", "1000")
    monkeypatch.setattr(parser, "extract_pdf_text", lambda _: (
        "--- PDF PAGE 1 ---\n" + "a" * 700 + "\n\n--- PDF PAGE 2 ---\n" + "b" * 700
    ))
    requests = api(json.dumps({"clauses": [{
        "id": "c1", "header": "Terms", "text": "Extracted text", "page_number": 1,
    }]}))
    clauses = parse_contract_with_gemini(b"test PDF")
    assert len(requests) == 2
    assert len({clause["id"] for clause in clauses}) == 2
    assert "PDF PAGE 1" in json.loads(requests[0].content)["messages"][1]["content"]
    assert "PDF PAGE 2" in json.loads(requests[1].content)["messages"][1]["content"]


@pytest.mark.parametrize("content", ["not json", '{"wrong_field": true}'])
def test_invalid_model_output_is_rejected(api, content):
    api(content)
    with pytest.raises(ValueError, match="invalid response"):
        llm.generate_structured(
            contents=["test"], system_instruction="JSON", response_schema=CheckResponse,
        )


def test_output_limit_is_reported(api):
    api('{"ok":', finish_reason="length")
    with pytest.raises(ValueError, match="truncated"):
        llm.generate_structured(
            contents=["test"], system_instruction="JSON", response_schema=CheckResponse,
        )


def test_authentication_error_is_actionable_without_exposing_key(api):
    api("", status=401)
    with pytest.raises(ValueError, match="HTTP 401") as error:
        llm.generate_structured(
            contents=["test"], system_instruction="JSON", response_schema=CheckResponse,
        )
    assert "test-secret" not in str(error.value)


def test_context_overflow_is_reported_as_context_error(monkeypatch, api):
    real_client = httpx.Client
    def handler(request):
        return httpx.Response(400, json={"error": {"message": "ContextWindowExceededError: maximum context length exceeded; test-secret"}})
    monkeypatch.setattr(llm.httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    with pytest.raises(llm.LLMContextLimitError, match="context limit") as error:
        llm.generate_structured(contents=["test"], system_instruction="JSON", response_schema=CheckResponse)
    assert "test-secret" not in str(error.value)


def test_blank_pdf_fails_after_ocr_before_network_request(api):
    requests = api('{"ok": true}')
    with pytest.raises(ValueError, match="OCR"):
        llm.generate_structured(
            contents=[make_pdf("")], system_instruction="JSON", response_schema=CheckResponse,
        )
    assert not requests


def test_health_does_not_require_llm_credentials(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert client.get("/health").json() == {"status": "ok"}
