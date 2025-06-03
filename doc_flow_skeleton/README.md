# Document Workflow Skeleton

This is a minimal Flask-based skeleton for a document workflow system.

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
   - `GET /documents` — list document IDs
   - `GET /documents/<id>` — get document content
   - `POST /documents` — create or replace a document (expects JSON with `id` and `content`)

This is only a starting point for further development.
