# Restated AI — local LLM and table consolidation fork

This MIT-licensed fork of [Restated AI](https://github.com/Flosters/Restated-AI) adds local LLM inference and structured, auditable amendment application, including tabular price lists and annexes. Original MIT attribution is retained in LICENSE.

**Pilot software.** The app does not have production authentication or tenant isolation. Run it on a trusted host/loopback or behind an authenticated gateway. Do not expose it directly on the Internet. Generated editions require human verification.

## Quick start (Docker Compose)

1. Run an OpenAI-compatible LLM server (vLLM, LiteLLM, Ollama, LM Studio, etc.) reachable from the backend container. This project does not start or download a model.
2. Copy the example environment file:

    cp .env.example .env

3. Edit .env (do not commit keys):

    LLM_PROVIDER=openai
    LLM_BASE_URL=http://host.docker.internal:8001/v1
    LLM_MODEL=your-served-model-name
    LLM_API_KEY=
    LLM_RESPONSE_FORMAT=json_object
    LLM_PDF_MODE=text
    LLM_MAX_TOKENS=8192

   In Docker, use the host gateway or your internal model server DNS name, not localhost. The endpoint must accept POST /chat/completions relative to its base URL (usually ending /v1). Configure the model's actual served name, not necessarily its original Hugging Face ID. The key is optional. The model service must listen on an interface the container can reach.

4. Start and open http://localhost:3000:

    docker compose up --build -d
    docker compose logs -f backend

   Backend Swagger: http://localhost:8000/docs. Data lives in named SQLite and uploads volumes. Ports are bound to loopback by default. Building images downloads dependencies; runtime with the OpenAI-compatible provider makes no intentional external requests other than the configured LLM URL. For air-gapped builds, mirror base images, Python packages and npm packages.

## Manual development

Python 3.11+ and Node.js 20+ are required. Install a Unicode font such as DejaVu Sans for Cyrillic PDF export, or set PDF_FONT_PATH and PDF_FONT_BOLD_PATH.

    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env
    # Set LLM_BASE_URL to http://localhost:8001/v1 if model server is on this host
    uvicorn app.main:app --host 127.0.0.1 --port 8000

In a second terminal:

    cd frontend
    npm ci
    npm run dev

The original API endpoints and SQLite JSON storage remain in use. No new database columns are required for structured tables. Reimport old contracts to extract tables from the original PDFs.

## Model configuration

| Variable | Purpose |
| --- | --- |
| LLM_PROVIDER | openai (default) or gemini (explicit legacy opt-in) |
| LLM_BASE_URL | Required OpenAI-compatible base URL, normally ending in /v1 |
| LLM_MODEL | Required served model name |
| LLM_API_KEY | Optional bearer token; keep on the server |
| LLM_RESPONSE_FORMAT | json_object (default), json_schema, or none; choose supported server mode |
| LLM_PDF_MODE | text (native PDF text and detected grids) or vision (also send local page images to a VLM) |
| LLM_MAX_TOKENS | Maximum completion tokens; default 8192 |
| LLM_MAX_INPUT_CHARS | Maximum text context characters; default 300000 |
| LLM_MAX_PDF_PAGES | Maximum pages per PDF; default 40 |
| LLM_PDF_IMAGE_SCALE | Vision rendering scale, default 1.5 |
| LLM_TIMEOUT_SECONDS | Request timeout, default 300 |
| LLM_TEMPERATURE | Default 0 |

LLM output is validated against Pydantic schemas. No silent truncation and no fallback to a cloud provider. JSON schema mode depends on server support; use json_object or none for servers that do not support it. Context length and JSON output quality depend on the chosen model and serving configuration.

The text mode uses pdfplumber locally. If a scanned page lacks extractable text, upload a PDF with an OCR text layer or use vision mode and a vision-language model supporting OpenAI image_url content. No standalone OCR service is bundled. Vision is not guaranteed to extract every cell correctly.

## Consolidating a contract

1. Upload the base agreement PDF, including any original annexes as pages in the same PDF.
2. Upload all amendment PDFs in one batch (include each amendment's attached annexes in that PDF).
3. The model extracts metadata and executable changes. Amendments are sorted by effective date; same-day documents retain their upload order.
4. The deterministic engine applies all validated edits in order. A failed operation or unresolved instruction rolls back the entire amendment batch.
5. The consolidated document shows ordinary clauses and structured tables. Click a table for before/after snapshots, source quote, source page and amendment PDF. Export the current text and tables as a Unicode PDF.

Example original:

| Service | Price |
| --- | --- |
| Depot repair | 85000 |
| Capital repair | 150000 |

Amendment: "In Annex 2, replace the price for Depot repair, 85000, with 92000." The LLM proposes:

    {
      "action": "UPDATE_TABLE_CELL",
      "target_clause_id": "table_p1_t1",
      "row_id": "r1",
      "column_id": "c2",
      "old_text": "85000",
      "new_text": "92000",
      "source_page": 1,
      "source_quote": "In Annex 2, replace the price for Depot repair, 85000, with 92000."
    }

Only that cell changes; all other cells remain untouched. Cell values are strings, preserving units, currencies and decimal separators. Table IDs, column IDs and row IDs are used for unambiguous targeting.

Supported operations: REPLACE, REPLACE_TEXT, INSERT_CLAUSE (including a new table), DELETE, SIDE_LETTER_TAG, UPDATE_TABLE_CELL, INSERT_TABLE_ROW, DELETE_TABLE_ROW, INSERT_TABLE_COLUMN, DELETE_TABLE_COLUMN, REPLACE_TABLE. Row/column deletion requires an exact snapshot of affected cells; a cell update requires the expected prior value. Table structure and unique IDs are validated. Missing targets are errors, never silently skipped.

## Verification and limitations

Run automated tests (no API key or live model needed):

    python -m pytest -q
    cd frontend && npm ci && npx tsc --noEmit

- Native grid extraction uses the first row as headers. The LLM locates detected grids and supplies captions; native grid cells are transferred directly, without LLM transcription. Detected grids cannot be silently omitted. For complete table replacement or insertion from an amendment, source_table_id points to the exact native PDF grid and copies all cells. Merged cells are flattened and page-spanning tables may become separate table objects. Complex unruled/multi-level tables and scans need evaluation.
- The model chooses the semantic target and proposed replacement. The engine validates structural consistency, not legal interpretation or truth of the cited quotation. Verify source evidence before relying on an edition.
- In this release only PDFs are supported, not separate XLSX/DOCX annex imports. Combine original appendices into the base PDF and each amendment's annexes into that amendment PDF.
- Documents effective in the future or earlier than already applied amendments are rejected rather than corrupting the current edition. Reimport the original and the complete sorted set for older amendments. Full as-of-date replay, retroactivity, revocation of previous amendments and priority resolution remain out of scope.
- Conditional side letters are shown as exceptions, not executed as unconditional replacements. Other unsupported conditional changes should be rejected as unresolved.
- Batch application is transactional; a one-shot import still creates the original contract before applying the amendment batch. SQLite and the synchronous parser are intended for a single-instance pilot, not concurrent editing at scale.
- The original app has no enterprise identity/access control or secure document authorization. Keep access restricted; review dependencies and model licenses before corporate deployment.
- No live model benchmark or legal validation is implied by unit tests.

## License

MIT for application source; retain the upstream copyright and license. Third-party dependencies and your chosen LLM have independent licenses. Review their notices and license terms for your deployment.
