import io
import json

import httpx
import pytest
from reportlab.pdfgen import canvas

from app.llm import PDFPart, LLMConfig, _pdf_content, generate
from app.gemini_parser import generate_change_log, parse_contract_with_gemini
from app.schemas import AmendmentMetadata


def make_pdf(blank=False):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(300, 240))
    if not blank:
        c.drawString(20, 210, "Annex 2 - Prices")
        for x in (20, 170, 280):
            c.line(x, 100, x, 190)
        for y in (100, 130, 160, 190):
            c.line(20, y, 280, y)
        for x, y, text in [
            (25, 173, "Service"), (175, 173, "Price"),
            (25, 143, "Depot"), (175, 143, "85000"),
            (25, 113, "Capital"), (175, 113, "150000"),
        ]:
            c.drawString(x, y, text)
    c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture
def local_endpoint(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:8080/v1")
    monkeypatch.setenv("LLM_MODEL", "local-model")
    monkeypatch.setenv("LLM_API_KEY", "fake-test-key")
    monkeypatch.setenv("LLM_PDF_MODE", "text")
    monkeypatch.setenv("LLM_RESPONSE_FORMAT", "json_object")

    def install(result, finish_reason="stop"):
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={
                "choices": [{"finish_reason": finish_reason,
                             "message": {"content": json.dumps(result, ensure_ascii=False)}}]
            })
        real_client = httpx.Client
        monkeypatch.setattr("app.llm.httpx.Client",
                            lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
        return requests
    return install


def test_endpoint_model_key_and_structured_response(local_endpoint):
    reqs = local_endpoint({"title": "DS 1", "date": "2020-01-01"})
    result = generate(contents=["metadata"], config=LLMConfig("Extract metadata", AmendmentMetadata))
    assert result.parsed.title == "DS 1"
    assert len(reqs) == 1
    assert str(reqs[0].url) == "http://localhost:8080/v1/chat/completions"
    assert reqs[0].headers["Authorization"] == "Bearer fake-test-key"
    body = json.loads(reqs[0].content)
    assert body["model"] == "local-model"
    assert body["response_format"]["type"] == "json_object"
    assert isinstance(body["messages"][1]["content"], str)


def test_pdf_grid_extraction(local_endpoint):
    _, grids = _pdf_content(make_pdf())
    assert grids == {
        "table_p1_t1": [["Service", "Price"], ["Depot", "85000"], ["Capital", "150000"]]
    }
    result = {
        "clauses": [{
            "id": "table_p1_t1", "header": "Annex 2", "text": "",
            "page_number": 1,
            "table": {
                "columns": [{"id": "c1", "label": "Service"}, {"id": "c2", "label": "Price"}],
                "rows": [{"id": "r1", "cells": ["Depot", "85000"]},
                         {"id": "r2", "cells": ["Capital", "150000"]}],
            },
        }]
    }
    requests = local_endpoint(result)
    clauses = parse_contract_with_gemini(make_pdf())
    assert clauses[0]["table"]["rows"][0]["cells"][1] == "85000"
    request = json.loads(requests[0].content)
    assert "table_p1_t1" in request["messages"][1]["content"]


def test_detected_table_cannot_be_omitted(local_endpoint):
    local_endpoint({"clauses": [{"id": "c1", "header": "Annex 2", "text": "Prices", "page_number": 1}]})
    with pytest.raises(ValueError, match="omitted"):
        parse_contract_with_gemini(make_pdf())


def test_blank_pdf_requires_ocr_or_vision(local_endpoint, monkeypatch):
    with pytest.raises(ValueError, match="no extractable text"):
        _pdf_content(make_pdf(blank=True))
    monkeypatch.setenv("LLM_PDF_MODE", "vision")
    parts, _ = _pdf_content(make_pdf(blank=True))
    images = [p for p in parts if p["type"] == "image_url"]
    assert len(images) == 1
    assert images[0]["image_url"]["url"].startswith("data:image/png;base64,")


def test_incomplete_response_not_applied(local_endpoint):
    local_endpoint({"title": "DS 1", "date": "2020-01-01"}, finish_reason="length")
    with pytest.raises(ValueError, match="did not complete"):
        generate(contents=["metadata"], config=LLMConfig("Extract", AmendmentMetadata))


def test_unresolved_amendment_is_rejected(local_endpoint):
    local_endpoint({"changes": [], "unresolved": ["Unknown target table"]})
    with pytest.raises(ValueError, match="Unresolved amendment"):
        generate_change_log([], make_pdf())


def test_original_table_hydrates_from_grid_without_transcription(local_endpoint):
    local_endpoint({"clauses": [
        {"id": "table_p1_t1", "header": "Annex 2", "text": "", "page_number": 1}
    ]})
    clauses = parse_contract_with_gemini(make_pdf())
    assert clauses[0]["table"]["columns"][1] == {"id": "c2", "label": "Price"}
    assert clauses[0]["table"]["rows"][1] == {"id": "r2", "cells": ["Capital", "150000"]}


def test_replacement_table_hydrates_from_amendment_grid(local_endpoint):
    local_endpoint({
        "changes": [{
            "action": "REPLACE_TABLE", "target_clause_id": "annex_2_table",
            "source_quote": "Replace Annex 2", "source_page": 1,
            "source_table_id": "table_p1_t1",
        }],
        "unresolved": [],
    })
    changes = generate_change_log([], make_pdf())
    assert changes[0].table.rows[0].cells == ["Depot", "85000"]
    assert changes[0].source_table_id == "table_p1_t1"


def test_insertion_table_hydrates_from_amendment_grid(local_endpoint):
    local_endpoint({
        "changes": [{
            "action": "INSERT_CLAUSE", "target_clause_id": "c1",
            "source_quote": "Add Annex 2", "source_page": 1,
            "source_table_id": "table_p1_t1",
            "new_clause": {"id": "annex_2_table", "header": "Annex 2", "text": "", "page_number": 1},
        }],
        "unresolved": [],
    })
    changes = generate_change_log([], make_pdf())
    assert changes[0].new_clause.table.rows[1].cells == ["Capital", "150000"]


def test_nonexistent_amendment_source_grid_fails(local_endpoint):
    local_endpoint({
        "changes": [{
            "action": "REPLACE_TABLE", "target_clause_id": "annex_2_table",
            "source_quote": "Replace Annex 2", "source_page": 1,
            "source_table_id": "table_p99_t1",
        }],
        "unresolved": [],
    })
    with pytest.raises(ValueError, match="Unknown amendment source table"):
        generate_change_log([], make_pdf())
