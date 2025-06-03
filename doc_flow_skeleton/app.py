"""Простое приложение документооборота.

Теперь документы хранятся в базе SQLite вместо JSON-файла. Приложение
реализует базовые операции: создание, чтение, обновление, удаление и смену
статуса документа.
"""

from datetime import datetime

from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
import os

app = Flask(__name__)
db_path = os.path.join(os.path.dirname(__file__), "documents.db")
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
db = SQLAlchemy(app)


class Document(db.Model):
    """Модель документа."""

    id = db.Column(db.String, primary_key=True)
    content = db.Column(db.Text, default="")
    status = db.Column(db.String, default="draft")
    created_at = db.Column(db.String)
    updated_at = db.Column(db.String)


db.create_all()

@app.route('/documents', methods=['GET'])
def list_documents():
    """Возвращает список метаданных документов."""
    meta = [
        {
            "id": doc.id,
            "status": doc.status,
            "created_at": doc.created_at,
            "updated_at": doc.updated_at,
        }
        for doc in Document.query.all()
    ]
    return jsonify(meta)

@app.route('/documents/<doc_id>', methods=['GET'])
def get_document(doc_id):
    """Получить документ по его идентификатору."""
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    return jsonify({
        "id": doc.id,
        "content": doc.content,
        "status": doc.status,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    })

@app.route('/documents', methods=['POST'])
def add_document():
    """Создать новый документ."""
    data = request.json or {}
    doc_id = data.get("id")
    content = data.get("content", "")
    if not doc_id:
        return jsonify({"error": "id required"}), 400
    now = datetime.utcnow().isoformat()
    doc = Document(
        id=doc_id,
        content=content,
        status="draft",
        created_at=now,
        updated_at=now,
    )
    db.session.add(doc)
    db.session.commit()
    return jsonify({"status": "created", "id": doc_id}), 201


@app.route('/documents/<doc_id>', methods=['PUT'])
def update_document(doc_id):
    """Обновить содержимое существующего документа."""
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    data = request.json or {}
    content = data.get("content")
    if content is not None:
        doc.content = content
    doc.updated_at = datetime.utcnow().isoformat()
    db.session.commit()
    return jsonify({"status": "updated", "id": doc_id})


@app.route('/documents/<doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    """Удалить документ."""
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    db.session.delete(doc)
    db.session.commit()
    return jsonify({"status": "deleted", "id": doc_id})


@app.route('/documents/<doc_id>/status', methods=['POST'])
def update_status(doc_id):
    """Сменить статус документа."""
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    data = request.json or {}
    status = data.get("status")
    if status not in {"draft", "approved", "archived"}:
        return jsonify({"error": "invalid status"}), 400
    doc.status = status
    doc.updated_at = datetime.utcnow().isoformat()
    db.session.commit()
    return jsonify({"status": "updated", "id": doc_id})

if __name__ == '__main__':
    app.run(debug=True)
