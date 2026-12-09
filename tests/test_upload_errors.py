from unittest.mock import patch, AsyncMock
from concurrent.futures import ThreadPoolExecutor
from threading import Event


def test_amendment_context_error_is_not_reported_as_missing_contract(client, db):
    from app.models import ContractModel
    contract = ContractModel(filename="original.pdf", clauses=[])
    db.add(contract)
    db.commit()
    with patch("app.main.process_batch_amendments", new=AsyncMock(side_effect=ValueError("LLM context limit"))):
        response = client.post(f"/contracts/{contract.id}/amend", files={"files": ("amendment.pdf", b"pdf", "application/pdf")})
    assert response.status_code == 422
    assert response.json()["detail"] == "LLM context limit"


def test_missing_contract_still_returns_not_found(client):
    response = client.post("/contracts/9999/amend", files={"files": ("amendment.pdf", b"pdf", "application/pdf")})
    assert response.status_code == 404


def test_failed_parse_returns_error_status_and_creates_no_contract(client, db, monkeypatch, tmp_path):
    from app.models import ContractModel

    monkeypatch.chdir(tmp_path)
    with patch("app.main.parse_contract_with_gemini", side_effect=ValueError("OCR could not read this scan")):
        response = client.post("/upload", files={"files": ("scan.pdf", b"test", "application/pdf")})
    assert response.status_code == 422
    assert response.json()["detail"] == "OCR could not read this scan"
    assert db.query(ContractModel).count() == 0


def test_health_remains_available_during_long_running_ocr(client, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    started, release = Event(), Event()

    def recognize(_):
        started.set()
        release.wait(timeout=5)
        raise ValueError("Test recognition completed")

    with patch("app.main.parse_contract_with_gemini", side_effect=recognize):
        with ThreadPoolExecutor(max_workers=1) as executor:
            upload = executor.submit(
                client.post, "/upload", files={"files": ("scan.pdf", b"test", "application/pdf")},
            )
            try:
                assert started.wait(timeout=2)
                assert client.get("/health").status_code == 200
                assert not upload.done()
            finally:
                release.set()
            assert upload.result(timeout=2).status_code == 422
