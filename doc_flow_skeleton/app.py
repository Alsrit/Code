"""Simple document workflow application.

This small Flask app implements a minimal document management system. It keeps
documents in a JSON file so they persist across restarts and allows basic CRUD
operations as well as status management. The goal is to provide a slightly more
"substantial" example compared to the initial skeleton.
"""

from datetime import datetime
import json
import os

from flask import Flask, request, jsonify


app = Flask(__name__)

DATA_FILE = os.path.join(os.path.dirname(__file__), "documents.json")


def load_documents():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_documents():
    with open(DATA_FILE, "w", encoding="utf-8") as fh:
        json.dump(documents, fh, ensure_ascii=False, indent=2)


documents = load_documents()

@app.route('/documents', methods=['GET'])
def list_documents():
    """Return list of document metadata."""
    meta = [
        {
            "id": doc_id,
            "status": doc.get("status", "draft"),
            "created_at": doc.get("created_at"),
            "updated_at": doc.get("updated_at"),
        }
        for doc_id, doc in documents.items()
    ]
    return jsonify(meta)

@app.route('/documents/<doc_id>', methods=['GET'])
def get_document(doc_id):
    """Retrieve a document by ID."""
    doc = documents.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    result = {"id": doc_id}
    result.update(doc)
    return jsonify(result)

@app.route('/documents', methods=['POST'])
def add_document():
    """Create a new document."""
    data = request.json or {}
    doc_id = data.get("id")
    content = data.get("content", "")
    if not doc_id:
        return jsonify({"error": "id required"}), 400
    now = datetime.utcnow().isoformat()
    documents[doc_id] = {
        "content": content,
        "status": "draft",
        "created_at": now,
        "updated_at": now,
    }
    save_documents()
    return jsonify({"status": "created", "id": doc_id}), 201


@app.route('/documents/<doc_id>', methods=['PUT'])
def update_document(doc_id):
    """Update an existing document's content."""
    doc = documents.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    data = request.json or {}
    content = data.get("content")
    if content is not None:
        doc["content"] = content
    doc["updated_at"] = datetime.utcnow().isoformat()
    documents[doc_id] = doc
    save_documents()
    return jsonify({"status": "updated", "id": doc_id})


@app.route('/documents/<doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    """Delete a document."""
    if doc_id not in documents:
        return jsonify({"error": "not found"}), 404
    del documents[doc_id]
    save_documents()
    return jsonify({"status": "deleted", "id": doc_id})


@app.route('/documents/<doc_id>/status', methods=['POST'])
def update_status(doc_id):
    """Change a document's status."""
    doc = documents.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    data = request.json or {}
    status = data.get("status")
    if status not in {"draft", "approved", "archived"}:
        return jsonify({"error": "invalid status"}), 400
    doc["status"] = status
    doc["updated_at"] = datetime.utcnow().isoformat()
    save_documents()
    return jsonify({"status": "updated", "id": doc_id})

if __name__ == '__main__':
    app.run(debug=True)
