from copy import deepcopy
from unittest.mock import patch
import asyncio
import io

import pytest
from starlette.datastructures import UploadFile

from app.amendment import apply_amendment, plan_changes, process_batch_amendments
from app.models import Amendment, ClauseVersion, ContractModel
from app.schemas import AmendmentMetadata, ChangeLogItem, TableData
from app.table_ops import sync_table_text


def example():
    return sync_table_text({
        "id": "table_p1_t1",
        "header": "Приложение № 2 — Прейскурант",
        "text": "",
        "page_number": 1,
        "table": {
            "columns": [
                {"id": "service", "label": "Работа"},
                {"id": "price", "label": "Цена, руб."},
            ],
            "rows": [
                {"id": "depot", "cells": ["Деповской ремонт", "85000"]},
                {"id": "capital", "cells": ["Капитальный ремонт", "150000"]},
            ],
        },
    })


def op(action, **kwargs):
    return ChangeLogItem(
        action=action,
        target_clause_id="table_p1_t1",
        source_quote="Изменить таблицу приложения № 2",
        source_page=1,
        **kwargs,
    )


def test_cell_update_preserves_every_other_cell():
    original = example()
    before = deepcopy(original)
    result, audit = plan_changes([original], [op(
        "UPDATE_TABLE_CELL", row_id="depot", column_id="price",
        old_text="85000", new_text="92000",
    )])
    assert original == before
    assert result[0]["table"]["rows"] == [
        {"id": "depot", "cells": ["Деповской ремонт", "92000"]},
        {"id": "capital", "cells": ["Капитальный ремонт", "150000"]},
    ]
    assert audit[0][1] == before
    assert audit[0][2] == result[0]


def test_insert_delete_rows_and_columns_sequentially():
    changes = [
        op("INSERT_TABLE_ROW", position=1,
           row={"id": "other", "cells": ["ТО", "1000"]}),
        op("INSERT_TABLE_COLUMN", position=1,
           column={"id": "unit", "label": "Ед."}, column_values=["шт.", "шт.", "шт."]),
        op("UPDATE_TABLE_CELL", row_id="other", column_id="unit",
           old_text="шт.", new_text="услуга"),
        op("DELETE_TABLE_ROW", row_id="capital",
           expected_cells=["Капитальный ремонт", "шт.", "150000"]),
        op("DELETE_TABLE_COLUMN", column_id="unit",
           expected_cells=["шт.", "услуга"]),
    ]
    result, audit = plan_changes([example()], changes)
    assert len(audit) == 5
    assert result[0]["table"]["rows"] == [
        {"id": "depot", "cells": ["Деповской ремонт", "85000"]},
        {"id": "other", "cells": ["ТО", "1000"]},
    ]


def test_replace_table_and_insert_new_table():
    replacement = {
        "columns": [{"id": "code", "label": "Код"}],
        "rows": [{"id": "r1", "cells": ["A"]}],
    }
    new_clause = {
        "id": "annex_3_table", "header": "Приложение № 3",
        "text": "", "page_number": 2, "table": replacement,
    }
    result, _ = plan_changes([example()], [
        op("REPLACE_TABLE", table=replacement),
        op("INSERT_CLAUSE", new_clause=new_clause),
    ])
    assert [c["id"] for c in result] == ["table_p1_t1", "annex_3_table"]
    assert all(c["table"] == replacement for c in result)


@pytest.mark.parametrize("change", [
    op("UPDATE_TABLE_CELL", row_id="missing", column_id="price", old_text="85000", new_text="92000"),
    op("UPDATE_TABLE_CELL", row_id="depot", column_id="price", old_text="WRONG", new_text="92000"),
    op("INSERT_TABLE_ROW", row={"id": "depot", "cells": ["A", "B"]}),
    op("INSERT_TABLE_ROW", row={"id": "r3", "cells": ["A"]}),
    op("DELETE_TABLE_COLUMN", column_id="price", expected_cells=["wrong"]),
    op("DELETE_TABLE_ROW", row_id="depot", expected_cells=["wrong"]),
    op("REPLACE", new_text="unstructured rewrite"),
])
def test_invalid_operations_fail_without_mutation(change):
    original = example()
    before = deepcopy(original)
    with pytest.raises(ValueError):
        plan_changes([original], [change])
    assert original == before


def test_ambiguous_text_patch_and_unknown_target_fail():
    clause = {"id": "c1", "header": "1", "text": "aaa", "page_number": 1}
    with pytest.raises(ValueError):
        plan_changes([clause], [ChangeLogItem(action="REPLACE_TEXT", target_clause_id="c1",
                                            old_text="aa", new_text="bb")])
    with pytest.raises(ValueError):
        plan_changes([clause], [ChangeLogItem(action="DELETE", target_clause_id="missing")])


def test_persist_table_history_and_export(client, db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    contract = ContractModel(filename="contract.pdf", clauses=[example()])
    db.add(contract)
    db.commit()
    contract_id = contract.id
    with patch("app.amendment.generate_change_log", return_value=[
        op("UPDATE_TABLE_CELL", row_id="depot", column_id="price",
           old_text="85000", new_text="92000"),
    ]):
        apply_amendment(contract_id, b"mock-pdf", db, filename="ds_1.pdf",
                        metadata={"title": "ДС № 1", "date": "2020-01-01"})
    current = client.get(f"/contracts/{contract_id}").json()["clauses"][0]
    assert current["table"]["rows"][0]["cells"][1] == "92000"
    assert current["type"] == "modified"
    response = client.get(f"/contracts/{contract_id}/clauses/table_p1_t1/history")
    assert response.status_code == 200
    versions = response.json()["versions"]
    assert [v["action"] for v in versions] == ["ORIGINAL", "UPDATE_TABLE_CELL"]
    assert versions[0]["metadata"]["table"]["rows"][0]["cells"][1] == "85000"
    assert versions[1]["metadata"]["table"]["rows"][0]["cells"][1] == "92000"
    assert versions[1]["metadata"]["source_page"] == 1
    assert versions[1]["amendment"]["file_path"].endswith("ds_1.pdf")
    export = client.get(f"/contracts/{contract_id}/export")
    assert export.status_code == 200
    import pdfplumber
    with pdfplumber.open(io.BytesIO(export.content)) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "92000" in text
    assert "Деповской ремонт" in text
    assert "85000" not in text


def test_failed_batch_rolls_back_all_changes(db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    contract = ContractModel(filename="contract.pdf", clauses=[example()])
    db.add(contract)
    db.commit()
    contract_id = contract.id
    first = UploadFile(file=io.BytesIO(b"first"), filename="one.pdf")
    second = UploadFile(file=io.BytesIO(b"second"), filename="two.pdf")
    changes = [
        [op("UPDATE_TABLE_CELL", row_id="depot", column_id="price",
            old_text="85000", new_text="92000")],
        [op("UPDATE_TABLE_CELL", row_id="depot", column_id="price",
            old_text="WRONG", new_text="95000")],
    ]
    with patch("app.amendment.extract_amendment_metadata", side_effect=[
        AmendmentMetadata(title="First", date="2020-01-01"),
        AmendmentMetadata(title="Second", date="2020-02-01"),
    ]), patch("app.amendment.generate_change_log", side_effect=changes):
        with pytest.raises(ValueError):
            asyncio.run(process_batch_amendments(contract_id, [first, second], db))
    db.refresh(contract)
    assert contract.clauses == [example()]
    assert db.query(Amendment).filter_by(contract_id=contract_id).count() == 0
    assert db.query(ClauseVersion).filter_by(contract_id=contract_id).count() == 0
    assert not list((tmp_path / "app/static/uploads").glob("*.pdf"))


def test_reject_out_of_order_amendment(db, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    contract = ContractModel(filename="contract.pdf", clauses=[example()])
    db.add(contract)
    db.commit()
    with patch("app.amendment.generate_change_log", return_value=[]):
        apply_amendment(contract.id, b"dummy", db, metadata={"date": "2020-05-01"})
        with pytest.raises(ValueError, match="Out-of-order"):
            apply_amendment(contract.id, b"dummy", db, metadata={"date": "2020-04-01"})
