"""Apply a validated, ordered change log transactionally, with full audit snapshots."""
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from .models import ContractModel, ClauseVersion, Amendment
from .gemini_parser import generate_change_log, extract_amendment_metadata
from .schemas import ChangeLogAction as A
from .table_ops import TABLE_ACTIONS, apply_table_change, sync_table_text


class ContractNotFound(ValueError):
    pass


def plan_changes(clauses, changes, reserved_ids=()):
    """Pure change application; no DB writes until every operation validates."""
    current = deepcopy(clauses)
    used_ids = {c["id"] for c in current} | set(reserved_ids)
    if len({c["id"] for c in current}) != len(current):
        raise ValueError("Current contract contains duplicate clause IDs")
    audit = []
    for item in changes:
        action = item.action
        matches = [i for i, c in enumerate(current) if c["id"] == item.target_clause_id]
        if len(matches) != 1:
            raise ValueError(f"Unknown or ambiguous target: {item.target_clause_id}")
        index = matches[0]
        before = deepcopy(current[index])
        after = deepcopy(before)
        if action in TABLE_ACTIONS:
            after = apply_table_change(before, item)
        elif action == A.INSERT_CLAUSE:
            if item.new_clause is None:
                raise ValueError("INSERT_CLAUSE requires new_clause")
            after = sync_table_text(item.new_clause.model_dump(exclude_none=True))
            if after["id"] in used_ids:
                raise ValueError(f"Clause ID already used: {after['id']}")
            if after.get("table") and (not item.source_quote or not item.source_page):
                raise ValueError("New tables require source_quote and source_page")
            used_ids.add(after["id"])
            current.insert(index if item.insert_before else index + 1, after)
            before = None
        elif action == A.REPLACE:
            if before.get("table"):
                raise ValueError("Use structured table operations, not REPLACE, for tables")
            if item.new_text is None:
                raise ValueError("REPLACE requires new_text")
            after["text"] = item.new_text
        elif action == A.REPLACE_TEXT:
            if before.get("table"):
                raise ValueError("Use UPDATE_TABLE_CELL for tables")
            old = item.old_text
            if (not old or item.new_text is None or old not in before["text"]
                    or before["text"].find(old) != before["text"].rfind(old)):
                raise ValueError("REPLACE_TEXT requires exactly one matching old_text")
            after["text"] = before["text"].replace(old, item.new_text, 1)
        elif action == A.DELETE:
            if before.get("table") and (not item.source_quote or not item.source_page):
                raise ValueError("Table deletion requires source_quote and source_page")
            current.pop(index)
            after = None
        elif action == A.SIDE_LETTER_TAG:
            if not item.side_letter_text:
                raise ValueError("SIDE_LETTER_TAG requires side_letter_text")
            after.setdefault("metadata", {})["affected_by"] = "Side Letter"
            after["metadata"]["side_letter_text"] = item.side_letter_text
        else:
            raise ValueError(f"Unsupported action {action}")
        if action not in {A.INSERT_CLAUSE, A.DELETE}:
            current[index] = after
        audit.append((item, before, deepcopy(after)))
    return current, audit


def _effective_date(value):
    try:
        # Legacy records may contain an ISO timestamp instead of just a date.
        return date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        raise ValueError(f"Invalid amendment effective date: {value!r}") from None


def _validate_date(contract, effective):
    if effective > date.today():
        raise ValueError("Future-effective amendment: cannot apply to the current edition")
    previous = [_effective_date(a.effective_date or a.upload_timestamp) for a in contract.amendments]
    if previous and effective < max(previous):
        raise ValueError(
            "Out-of-order amendment. Reimport the original and all amendments in chronological order."
        )
    # Same-day amendments retain explicit upload order.


def apply_amendment(
    contract_id: int,
    amendment_pdf_bytes: bytes,
    db: Session,
    filename: str = "amendment.pdf",
    metadata: dict = None,
    file_path: str = None,
    *,
    commit: bool = True,
    created_files: list = None,
):
    """Apply one amendment, atomically by default. Batch callers own the transaction."""
    contract = db.query(ContractModel).filter(ContractModel.id == contract_id).with_for_update().first()
    if not contract:
        raise ContractNotFound(f"Contract with ID {contract_id} not found.")
    timestamp = datetime.now(timezone.utc).isoformat()
    title = metadata.get("title", filename) if metadata else filename
    effective = _effective_date(metadata["date"]) if metadata else date.today()
    _validate_date(contract, effective)

    # Model output is a proposal, not an instruction to write directly to the DB.
    change_log = generate_change_log(contract.clauses, amendment_pdf_bytes)
    reserved_ids = [r[0] for r in db.query(ClauseVersion.clause_id)
                    .filter(ClauseVersion.contract_id == contract_id).all()]
    final_clauses, audit = plan_changes(contract.clauses, change_log, reserved_ids)

    created = None
    try:
        if not file_path:
            upload_dir = Path("app/static/uploads")
            upload_dir.mkdir(parents=True, exist_ok=True)
            basename = Path(filename.replace("\\", "/")).name or "amendment.pdf"
            created = upload_dir / (uuid4().hex + "_" + basename)
            created.write_bytes(amendment_pdf_bytes)
            file_path = str(created.relative_to(Path("app")))
            if created_files is not None:
                created_files.append(created)
        amendment = Amendment(
            contract_id=contract.id,
            filename=filename,
            file_path=file_path,
            upload_timestamp=effective.isoformat(),  # legacy UI compatibility
            effective_date=effective.isoformat(),
            description=f"Title: {title} | Date: {effective.isoformat()}",
        )
        db.add(amendment)
        db.flush()
        for item, before, after in audit:
            subject = after if after is not None else before
            change_metadata = {
                "previous_text": before["text"] if before is not None else None,
                "previous_table": before.get("table") if before else None,
                "table": after.get("table") if after else None,
                "source_quote": item.source_quote,
                "source_page": item.source_page,
                "operation": item.model_dump(mode="json", exclude_none=True),
            }
            if item.action == A.DELETE:
                change_metadata.update({
                    "original_header": before.get("header", ""),
                    "original_id": before["id"],
                    "deletion_clause_text": item.deletion_clause_text or item.new_text or "",
                })
            if item.action == A.SIDE_LETTER_TAG:
                change_metadata.update({
                    "affected_by": "Side Letter",
                    "side_letter_text": item.side_letter_text,
                })
            db.add(ClauseVersion(
                contract_id=contract.id,
                amendment_id=amendment.id,
                clause_id=subject["id"],
                text=subject["text"],
                action=item.action.value,
                timestamp=timestamp,
                change_metadata=change_metadata,
            ))
        contract.clauses = final_clauses
        db.flush()
        result = {
            "status": "success",
            "amendment_id": amendment.id,
            "changes_applied": len(audit),
            "title": title,
        }
        if commit:
            db.commit()
        return result
    except Exception:
        if commit:
            db.rollback()
            if created is not None:
                created.unlink(missing_ok=True)
        raise


async def process_batch_amendments(contract_id: int, files: list, db: Session):
    """Sort by effective date; either commit the entire batch or none of it."""
    from .gemini_parser import generate_bullet_summary, extract_parties_from_clauses

    created_files = []
    try:
        contract = db.query(ContractModel).filter(ContractModel.id == contract_id).with_for_update().first()
        if contract is None:
            raise ContractNotFound(f"Contract with ID {contract_id} not found.")
        inputs = []
        for file in files:
            content = await file.read()
            await file.seek(0)
            meta = extract_amendment_metadata(content)
            effective = _effective_date(meta.date)
            _validate_date(contract, effective)
            inputs.append((effective, file.filename, content, meta.model_dump()))
        inputs.sort(key=lambda i: i[0])

        results = []
        for _, filename, content, metadata in inputs:
            results.append(apply_amendment(
                contract_id, content, db, filename=filename, metadata=metadata,
                commit=False, created_files=created_files,
            ))
            # Invalidate relationship cache after adding an amendment by FK.
            db.expire(contract, ["amendments"])

        parties = extract_parties_from_clauses(contract.clauses)
        if parties:
            contract.parties = parties
        amendments_data = [
            {"filename": a.filename, "upload_timestamp": a.upload_timestamp}
            for a in contract.amendments
        ]
        contract.bullet_summary = generate_bullet_summary(
            contract.clauses, amendments_data, contract.parties or [],
        )
        db.commit()
        return {
            "status": "batch_completed",
            "processed_count": len(results),
            "total_changes": sum(r["changes_applied"] for r in results),
            "history": [r["title"] for r in results],
        }
    except Exception:
        db.rollback()
        for path in created_files:
            path.unlink(missing_ok=True)
        raise
