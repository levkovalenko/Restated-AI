from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TableColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_.-]+$")
    label: str


class TableRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_.-]+$")
    cells: list[str]


class TableData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    columns: list[TableColumn] = Field(min_length=1)
    rows: list[TableRow]

    @model_validator(mode="after")
    def check_grid(self):
        if len({c.id for c in self.columns}) != len(self.columns):
            raise ValueError("Duplicate column IDs")
        if len({r.id for r in self.rows}) != len(self.rows):
            raise ValueError("Duplicate row IDs")
        if any(len(r.cells) != len(self.columns) for r in self.rows):
            raise ValueError("Every row must have exactly one cell per column")
        return self


class Clause(BaseModel):
    id: str
    header: str
    text: str
    page_number: int = Field(ge=1)
    table: Optional[TableData] = None


class ContractAnalysis(BaseModel):
    clauses: list[Clause] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self):
        if len({c.id for c in self.clauses}) != len(self.clauses):
            raise ValueError("Duplicate clause IDs")
        return self


class ChangeLogAction(str, Enum):
    REPLACE = "REPLACE"
    REPLACE_TEXT = "REPLACE_TEXT"
    INSERT_CLAUSE = "INSERT_CLAUSE"
    DELETE = "DELETE"
    SIDE_LETTER_TAG = "SIDE_LETTER_TAG"
    UPDATE_TABLE_CELL = "UPDATE_TABLE_CELL"
    INSERT_TABLE_ROW = "INSERT_TABLE_ROW"
    DELETE_TABLE_ROW = "DELETE_TABLE_ROW"
    INSERT_TABLE_COLUMN = "INSERT_TABLE_COLUMN"
    DELETE_TABLE_COLUMN = "DELETE_TABLE_COLUMN"
    REPLACE_TABLE = "REPLACE_TABLE"


class ChangeLogItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: ChangeLogAction
    target_clause_id: str
    new_text: Optional[str] = None
    old_text: Optional[str] = None
    side_letter_text: Optional[str] = None
    deletion_clause_text: Optional[str] = None
    source_quote: Optional[str] = None
    source_table_id: Optional[str] = None  # native grid ID in the amendment PDF
    source_page: Optional[int] = Field(default=None, ge=1)
    new_clause: Optional[Clause] = None
    insert_before: bool = False
    row_id: Optional[str] = None
    column_id: Optional[str] = None
    row: Optional[TableRow] = None
    column: Optional[TableColumn] = None
    column_values: Optional[list[str]] = None
    expected_cells: Optional[list[str]] = None
    position: Optional[int] = Field(default=None, ge=0)
    table: Optional[TableData] = None


class ChangeLog(BaseModel):
    changes: list[ChangeLogItem]
    unresolved: list[str]
    no_changes_reason: Optional[str] = None


class AmendmentMetadata(BaseModel):
    title: str
    date: str
