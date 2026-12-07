export interface TableData {
    columns: { id: string; label: string }[];
    rows: { id: string; cells: string[] }[];
}

export interface Clause {
    id: string;
    header: string;
    text: string;
    page_number: number;
    table?: TableData | null;
    type?: 'added' | 'modified';
    side_letter_affected?: boolean;
    side_letter_text?: string;
    metadata?: {
        affected_by?: string;
        side_letter_text?: string;
    };
}

export interface SourceDocument {
    type: 'Original' | 'Amendment' | 'Side Letter';
    filename: string;
    file_path?: string | null;
    date: string | null;
}

export interface DeletedClause {
    id: string;
    header: string;
    text: string;
    deleted_by: number | null;
    table?: TableData | null;
}

export interface Contract {
    id: number;
    filename: string;
    clause_count: number;
    clauses: Clause[];
    is_amended: boolean;
    parties?: string[];
    ai_summary?: string;
    bullet_summary?: string[];
    agreement_type?: string;
    original_preamble?: string;
    source_documents?: SourceDocument[];
    deleted_clauses?: DeletedClause[];
    amendment_count?: number;
}

// New interface for dashboard card data (from /contracts endpoint)
export interface ContractListItem {
    id: number;
    filename: string;
    clause_count: number;
    is_amended: boolean;
    amendment_count: number;
    counterparty: string | null;
    parties: string[] | null;
    agreement_type: string | null;
    original_date: string | null;
    last_amended_date: string | null;
    bullet_summary: string[] | null;
}

export interface ClauseVersion {
    timestamp: string;
    action: 'REPLACE' | 'REPLACE_TEXT' | 'INSERT_CLAUSE' | 'DELETE' | 'SIDE_LETTER_TAG' | 'ORIGINAL' | 'UPDATE_TABLE_CELL' | 'INSERT_TABLE_ROW' | 'DELETE_TABLE_ROW' | 'INSERT_TABLE_COLUMN' | 'DELETE_TABLE_COLUMN' | 'REPLACE_TABLE';
    text: string;
    amendment?: {
        filename: string;
        description: string;
        file_path?: string | null;
        date: string | null;
    };
    metadata?: {
        affected_by?: string;
        side_letter_text?: string;
        deletion_clause_text?: string;
        original_header?: string;
        original_id?: string;
        table?: TableData | null;
        previous_table?: TableData | null;
        source_page?: number | null;
        source_quote?: string | null;
        operation?: Record<string, unknown>;
        [key: string]: any;
    };
}

export interface ClauseHistory {
    clause_id: string;
    versions: ClauseVersion[];
}
