"""Bounded amendment comparison with resumable results, without truncating clauses."""

import json
import logging
import os

from pydantic import BaseModel

from .document_parser import split_document, _cache_path
from .schemas import ChangeLogItem, ChangeLogAction

logger = logging.getLogger("uvicorn.error")


class ChangeLog(BaseModel):
    changes: list[ChangeLogItem]


def clause_batches(clauses, limit):
    if limit < 1000:
        raise ValueError("LLM_AMENDMENT_CONTEXT_CHARS must be at least 1000.")
    batches, current, size = [], [], 0
    for clause in clauses:
        entry = {key: clause[key] for key in ("id", "header", "text") if key in clause}
        length = len(json.dumps(entry, ensure_ascii=False))
        if current and size + length > limit:
            batches.append(current)
            current, size = [], 0
        current.append(entry)
        size += length
    if current:
        batches.append(current)
    return batches


def compare_amendment(clauses, text, prompt, generate):
    batches = clause_batches(clauses, int(os.getenv("LLM_AMENDMENT_CONTEXT_CHARS", "48000")))
    fragments = split_document(text, int(os.getenv("LLM_DOCUMENT_CHUNK_CHARS", "12000")))
    instruction = prompt + """
You are seeing one batch of the current contract and one fragment of its amendment.
Return changes ONLY for IDs present in this batch. If a referenced clause is absent,
return no change for it; other batches are processed separately. Never guess a target.
Do not treat a continuation, table or restated original as an instruction to replace
unrelated clauses. Return a JSON object with a changes array, which may be empty.
"""
    changes, seen = [], set()
    for page_index, fragment in enumerate(fragments, 1):
        for batch_index, batch in enumerate(batches, 1):
            context = "CURRENT CONTRACT CLAUSES (JSON):\n" + json.dumps(batch, ensure_ascii=False)
            cache_path = _cache_path("amendment-v1\n" + context + "\n" + fragment, instruction)
            result = None
            if cache_path and cache_path.is_file():
                try:
                    result = ChangeLog.model_validate_json(cache_path.read_text(encoding="utf-8"))
                except ValueError:
                    pass
            if result is None:
                logger.info("LLM: amendment fragment %d/%d, contract batch %d/%d", page_index, len(fragments), batch_index, len(batches))
                result = generate(contents=[context, fragment], system_instruction=instruction, response_schema=ChangeLog)
            else:
                logger.info("LLM: reusing amendment fragment %d/%d, contract batch %d/%d", page_index, len(fragments), batch_index, len(batches))
            allowed = {clause["id"] for clause in batch}
            for change in result.changes:
                if change.target_clause_id not in allowed:
                    raise ValueError("LLM selected a clause outside the compared batch; no amendment was applied.")
                if change.action == ChangeLogAction.REPLACE and not change.new_text:
                    raise ValueError("LLM returned an empty replacement; no amendment was applied.")
                signature = change.model_dump_json()
                if signature not in seen:
                    seen.add(signature)
                    changes.append(change)
            if cache_path:
                _save_change_log(cache_path, result)
    return changes


def _save_change_log(path, result):
    # Atomic replacement also makes an empty (valid) change list reusable.
    import tempfile
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        file.write(result.model_dump_json())
    os.replace(file.name, path)
