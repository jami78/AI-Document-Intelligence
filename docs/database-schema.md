# Database schema

## `documents`

| Column | Type | Meaning |
|---|---|---|
| `id` | UUID-like string | Primary key |
| `original_filename` | varchar | Display name supplied by uploader (basename only) |
| `stored_path` | text | Private storage path; never exposed as a public download URL |
| `file_type`, `mime_type` | varchar | Parser class and upload MIME metadata |
| `sha256` | varchar(64) | Content hash for exact-file duplicate detection |
| `file_size` | integer | Stored byte count |
| `status` | varchar | `queued`, `processing`, `completed`, `needs_review`, or `failed` |
| `stage`, `progress` | varchar / integer | Current processing step and percent |
| `page_count` | integer | PDF page, TIFF frame, or workbook sheet count |
| `extracted_text` | text | Full parser/OCR text output |
| `extracted_data` | JSON | Invoice fields and line items |
| `validation_errors` | JSON | Structured validation issues |
| `embedding` | JSON | Optional vector; replace with pgvector at scale |
| `processing_error` | text | Last job failure message |
| `created_at`, `updated_at` | timestamp | Lifecycle timestamps |

## `processing_events`

Append-only operational history: upload, start, extraction mode, embedding status, completion, failure, reprocess request, and manual correction.

## `document_revisions`

Stores the previous and updated invoice JSON, reviewer label, and timestamp whenever a correction is saved. In production, `changed_by` must come from authenticated identity rather than a client-supplied label.

## Relationships

```mermaid
erDiagram
    DOCUMENTS ||--o{ PROCESSING_EVENTS : has
    DOCUMENTS ||--o{ DOCUMENT_REVISIONS : has
    DOCUMENTS {
      string id PK
      string original_filename
      string status
      string sha256
      json extracted_data
      json validation_errors
      json embedding
    }
    PROCESSING_EVENTS {
      int id PK
      string document_id FK
      string event
      text details
      timestamp created_at
    }
    DOCUMENT_REVISIONS {
      int id PK
      string document_id FK
      json old_data
      json new_data
      string changed_by
      timestamp created_at
    }
```
