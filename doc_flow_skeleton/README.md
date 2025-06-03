# Document Workflow Example

This directory contains a small Flask-based document workflow application.
Documents are stored in a JSON file on disk so that they persist between restarts.

The API supports creation, reading, updating, deletion and status changes for
documents. Statuses can be `draft`, `approved` or `archived`.

## Usage

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Run the application:
   ```bash
   python app.py
   ```
3. API Endpoints:
   - `GET /documents` — list documents with metadata
   - `GET /documents/<id>` — get document by id
   - `POST /documents` — create a new document (`id` and `content` required)
   - `PUT /documents/<id>` — update document content
   - `DELETE /documents/<id>` — remove a document
   - `POST /documents/<id>/status` — set document status (`draft`, `approved`, `archived`)

Data is saved to `documents.json` next to the application.
