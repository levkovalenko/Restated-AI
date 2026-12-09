"""Resumable parsing of extracted contract text, including unstructured attachments."""

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import tempfile

from .schemas import ContractAnalysis

logger = logging.getLogger("uvicorn.error")
ATTACHMENT_INSTRUCTION = """
This input is only a fragment of a larger document. Tables, price lists, schedules,
attachments and unnumbered text are valid document content, even without legal clauses.
Extract them too. For a table or text you cannot segment, return one entry per page,
with a descriptive header and the full supplied text. Preserve numbers as provided;
do not invent or correct illegible values. Never return an empty clauses list for
nonempty document text. Use the supplied PDF PAGE markers as original page numbers.
"""


def split_document(text: str, limit: int) -> list[str]:
    if limit < 1000:
        raise ValueError("LLM_DOCUMENT_CHUNK_CHARS must be at least 1000.")
    chunks, current = [], ""
    for page in filter(str.strip, re.split(r"(?=--- PDF PAGE \d+ ---)", text)):
        marker, _, body = page.partition("\n")
        if not body.strip():
            continue
        for offset in range(0, len(body), limit):
            segment = f"{marker}\n{body[offset:offset + limit]}"
            if current and len(current) + len(segment) > limit:
                chunks.append(current)
                current = ""
            current += segment + "\n\n"
    if current:
        chunks.append(current)
    return chunks


def _cache_path(chunk, prompt):
    directory = os.getenv("LLM_CACHE_DIR", "")
    if not directory:
        return None
    identity = {key: os.getenv(key, "") for key in (
        "LLM_BASE_URL", "LLM_ENDPOINT", "LLM_MODEL", "LLM_MAX_TOKENS",
    )}
    digest = hashlib.sha256(json.dumps(
        ["document-v1", identity, prompt, chunk], ensure_ascii=False, sort_keys=True,
    ).encode()).hexdigest()
    return Path(directory) / f"{digest}.json"


def _save(path, clauses):
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        json.dump({"clauses": clauses}, file, ensure_ascii=False)
    os.replace(file.name, path)


def _ocr_entries(chunk):
    entries = []
    for page in filter(str.strip, re.split(r"(?=--- PDF PAGE \d+ ---)", chunk)):
        marker, _, body = page.partition("\n")
        number = re.search(r"PDF PAGE (\d+)", marker)
        if body.strip() and number:
            page_number = int(number.group(1))
            entries.append({
                "id": f"ocr_page_{page_number}",
                "header": f"Page {page_number} — OCR text (review required)",
                "text": body.strip(), "page_number": page_number,
                "extraction_status": "ocr_only",
            })
    return entries


def parse_document_text(text, system_prompt, generate):
    chunks = split_document(text, int(os.getenv("LLM_DOCUMENT_CHUNK_CHARS", "12000")))
    prompt = system_prompt + "\n" + ATTACHMENT_INSTRUCTION
    clauses, seen_ids = [], set()
    for index, chunk in enumerate(chunks, start=1):
        path = _cache_path(chunk, prompt)
        items = None
        if path and path.is_file():
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                ContractAnalysis.model_validate(saved)
                items = saved["clauses"] or None
            except (ValueError, KeyError, TypeError):
                logger.warning("LLM: invalid saved result for part %d; parsing again", index)
        if items is not None:
            logger.info("LLM: reusing saved document part %d/%d", index, len(chunks))
        else:
            logger.info("LLM: parsing document part %d/%d", index, len(chunks))
            items = []
            for attempt, instruction in enumerate((prompt, ATTACHMENT_INSTRUCTION)):
                try:
                    response = generate(contents=[chunk], system_instruction=instruction, response_schema=ContractAnalysis)
                    items = [clause.model_dump() for clause in response.clauses]
                except ValueError as exc:
                    if not any(reason in str(exc) for reason in (
                        "LLM output was truncated", "LLM returned an invalid response", "LLM returned empty content",
                    )):
                        raise
                    logger.warning("LLM: unusable model output for part %d/%d", index, len(chunks))
                if items:
                    break
                if attempt == 0:
                    logger.warning("LLM: empty/unusable part %d/%d; retrying as attachment text", index, len(chunks))
            if not items:
                items = _ocr_entries(chunk)
                logger.warning(
                    "LLM: part %d/%d retained as OCR text; manual review required", index, len(chunks),
                )
            if not items:
                raise ValueError(f"No readable content in document part {index}/{len(chunks)}.")
            _save(path, items)
        for source in items:
            item = dict(source)
            candidate, suffix = item["id"], 2
            while item["id"] in seen_ids:
                item["id"] = f"{candidate}_part_{index}_{suffix}"
                suffix += 1
            seen_ids.add(item["id"])
            clauses.append(item)
    logger.info("LLM: document parsed, %d clauses", len(clauses))
    return clauses
