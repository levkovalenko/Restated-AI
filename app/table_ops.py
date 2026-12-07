"""Deterministic, ID-addressed table edits and a readable audit snapshot."""
from copy import deepcopy

from .schemas import ChangeLogAction as A, ChangeLogItem, TableData


TABLE_ACTIONS = {
    A.UPDATE_TABLE_CELL, A.INSERT_TABLE_ROW, A.DELETE_TABLE_ROW,
    A.INSERT_TABLE_COLUMN, A.DELETE_TABLE_COLUMN, A.REPLACE_TABLE,
}


def table_text(table: dict) -> str:
    """Plain-text TSV for existing summaries and clause-history UI."""
    return "\n".join(
        "\t".join(cells)
        for cells in [
            [c["label"] for c in table["columns"]],
            *[r["cells"] for r in table["rows"]],
        ]
    )


def sync_table_text(clause: dict) -> dict:
    if clause.get("table") is not None:
        clause["table"] = TableData.model_validate(clause["table"]).model_dump()
        clause["text"] = table_text(clause["table"])
    return clause


def grid_to_table(grid: list[list[str]]) -> TableData:
    """Materialize an extracted grid without requiring the LLM to copy its cells."""
    if not grid or not grid[0]:
        raise ValueError("Empty PDF table grid")
    return TableData(
        columns=[{"id": f"c{i}", "label": label} for i, label in enumerate(grid[0], 1)],
        rows=[{"id": f"r{i}", "cells": cells} for i, cells in enumerate(grid[1:], 1)],
    )


def _assert_matches_grid(table: TableData, grid: list[list[str]], table_id: str):
    actual = [[column.label for column in table.columns]]
    actual.extend(row.cells for row in table.rows)
    if actual != grid:
        raise ValueError(f"Extracted cells do not match PDF evidence for {table_id}")


def materialize_original_tables(clauses: list[dict], grids: dict):
    """The model locates/captions detected grids; the engine supplies their exact cells."""
    by_id = {c["id"]: c for c in clauses}
    for table_id, grid in grids.items():
        clause = by_id.get(table_id)
        if clause is None:
            raise ValueError(f"Detected PDF table {table_id} was omitted")
        if clause.get("table") is not None:
            _assert_matches_grid(TableData.model_validate(clause["table"]), grid, table_id)
        elif clause.get("text", "").strip():
            raise ValueError(f"Table placeholder {table_id} must have empty text")
        clause["table"] = grid_to_table(grid).model_dump()
        clause["page_number"] = int(table_id.split("_")[1][1:])
        sync_table_text(clause)


def resolve_source_table(item: ChangeLogItem, grids: dict) -> ChangeLogItem:
    """Copy an amendment's complete native PDF table by evidence ID, not via LLM transcription."""
    if item.source_table_id is None:
        return item
    table_id = item.source_table_id
    if table_id not in grids:
        raise ValueError(f"Unknown amendment source table {table_id}")
    grid = grids[table_id]
    table = grid_to_table(grid)
    if item.action == A.REPLACE_TABLE:
        if item.table is not None:
            _assert_matches_grid(item.table, grid, table_id)
        return item.model_copy(update={"table": table})
    if item.action == A.INSERT_CLAUSE:
        if item.new_clause is None:
            raise ValueError("Source table insertion requires new_clause")
        if item.new_clause.table is not None:
            _assert_matches_grid(item.new_clause.table, grid, table_id)
        elif item.new_clause.text.strip():
            raise ValueError("New table placeholder must have empty text")
        clause = item.new_clause.model_copy(update={"table": table})
        return item.model_copy(update={"new_clause": clause})
    raise ValueError("source_table_id is only valid for REPLACE_TABLE or INSERT_CLAUSE")


def _index(items: list[dict], target: str | None, kind: str) -> int:
    matches = [i for i, item in enumerate(items) if item["id"] == target]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one {kind} ID {target!r}")
    return matches[0]


def _position(value: int | None, size: int) -> int:
    if value is None:
        return size
    if not 0 <= value <= size:
        raise ValueError("Insertion position outside the grid")
    return value


def apply_table_change(clause: dict, item: ChangeLogItem) -> dict:
    """Apply one operation, validating preconditions before committing it."""
    if not clause.get("table"):
        raise ValueError("Target clause is not a structured table")
    table = deepcopy(TableData.model_validate(clause["table"]).model_dump())
    columns, rows = table["columns"], table["rows"]
    action = item.action
    if not item.source_quote or not item.source_page:
        raise ValueError("Table changes require source_quote and source_page")
    if action == A.UPDATE_TABLE_CELL:
        r = _index(rows, item.row_id, "row")
        c = _index(columns, item.column_id, "column")
        if item.old_text is None or rows[r]["cells"][c] != item.old_text:
            raise ValueError("Cell precondition failed: old_text does not match")
        if item.new_text is None:
            raise ValueError("UPDATE_TABLE_CELL requires new_text")
        rows[r]["cells"][c] = item.new_text
    elif action == A.INSERT_TABLE_ROW:
        if item.row is None:
            raise ValueError("INSERT_TABLE_ROW requires row")
        rows.insert(_position(item.position, len(rows)), item.row.model_dump())
    elif action == A.DELETE_TABLE_ROW:
        r = _index(rows, item.row_id, "row")
        if item.expected_cells is None or rows[r]["cells"] != item.expected_cells:
            raise ValueError("Row precondition failed: expected_cells does not match")
        rows.pop(r)
    elif action == A.INSERT_TABLE_COLUMN:
        if item.column is None or item.column_values is None:
            raise ValueError("INSERT_TABLE_COLUMN requires column and column_values")
        if len(item.column_values) != len(rows):
            raise ValueError("column_values must have exactly one value per current row")
        c = _position(item.position, len(columns))
        columns.insert(c, item.column.model_dump())
        for row, value in zip(rows, item.column_values):
            row["cells"].insert(c, value)
    elif action == A.DELETE_TABLE_COLUMN:
        c = _index(columns, item.column_id, "column")
        if item.expected_cells != [row["cells"][c] for row in rows]:
            raise ValueError("Column precondition failed: expected_cells does not match")
        columns.pop(c)
        for row in rows:
            row["cells"].pop(c)
    elif action == A.REPLACE_TABLE:
        if item.table is None:
            raise ValueError("REPLACE_TABLE requires table")
        table = item.table.model_dump()
    else:
        raise ValueError(f"Unsupported table operation: {action}")
    return sync_table_text({**clause, "table": table})
