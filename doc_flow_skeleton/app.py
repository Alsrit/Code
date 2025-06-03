"""Простое приложение документооборота.

Теперь документы хранятся в базе SQLite вместо JSON-файла. Приложение
реализует базовые операции: создание, чтение, обновление, удаление и смену
статуса документа.
"""

from datetime import datetime

from flask import Flask, request, jsonify, render_template, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    login_required,
    logout_user,
    current_user,
)
import os

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-me")
db_path = os.path.join(os.path.dirname(__file__), "documents.db")
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
db = SQLAlchemy(app)

login_manager = LoginManager(app)


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


class Document(db.Model):
    """Модель документа."""

    id = db.Column(db.String, primary_key=True)
    content = db.Column(db.Text, default="")
    status = db.Column(db.String, default="draft")
    created_at = db.Column(db.String)
    updated_at = db.Column(db.String)


class User(UserMixin, db.Model):
    """Модель пользователя."""

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(128), nullable=False)


class DocumentVersion(db.Model):
    """История изменений документа."""

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String, db.ForeignKey("document.id"), nullable=False)
    content = db.Column(db.Text)
    status = db.Column(db.String)
    timestamp = db.Column(db.String)


def record_version(doc):
    """Сохранить текущую версию документа."""
    ver = DocumentVersion(
        document_id=doc.id,
        content=doc.content,
        status=doc.status,
        timestamp=datetime.utcnow().isoformat(),
    )
    db.session.add(ver)


db.create_all()


@app.route('/')
def index():
    """Главная страница со списком документов."""
    docs = Document.query.all()
    return render_template("index.html", docs=docs, user=current_user if current_user.is_authenticated else None)


@app.route('/documents/new', methods=['GET', 'POST'])
@login_required
def new_document_page():
    """Форма создания документа."""
    if request.method == 'POST':
        doc_id = request.form.get('id')
        content = request.form.get('content', '')
        if not doc_id:
            return "ID required", 400
        now = datetime.utcnow().isoformat()
        doc = Document(id=doc_id, content=content, status='draft', created_at=now, updated_at=now)
        db.session.add(doc)
        record_version(doc)
        db.session.commit()
        return redirect(url_for('index'))
    return render_template('create.html')


@app.route('/documents/<doc_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_document_page(doc_id):
    """Редактирование документа."""
    doc = Document.query.get(doc_id)
    if doc is None:
        return "Not found", 404
    if request.method == 'POST':
        doc.content = request.form.get('content', doc.content)
        status = request.form.get('status', doc.status)
        if status in {"draft", "approved", "archived"}:
            doc.status = status
        doc.updated_at = datetime.utcnow().isoformat()
        record_version(doc)
        db.session.commit()
        return redirect(url_for('index'))
    return render_template('edit.html', doc=doc)


@app.route('/documents/<doc_id>/delete', methods=['POST'])
@login_required
def delete_document_page(doc_id):
    """Удалить документ через веб-форму."""
    doc = Document.query.get(doc_id)
    if doc is not None:
        record_version(doc)
        db.session.delete(doc)
        db.session.commit()
    return redirect(url_for('index'))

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
@login_required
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
    record_version(doc)
    db.session.commit()
    return jsonify({"status": "created", "id": doc_id}), 201


@app.route('/users', methods=['POST'])
def add_user():
    """Создать нового пользователя."""
    data = request.json or {}
    username = data.get("username")
    password = data.get("password")
    if not username or not password:
        return jsonify({"error": "username and password required"}), 400
    if User.query.filter_by(username=username).first():
        return jsonify({"error": "exists"}), 400
    user = User(username=username, password=password)
    db.session.add(user)
    db.session.commit()
    return jsonify({"status": "created", "id": user.id}), 201


@app.route('/documents/<doc_id>', methods=['PUT'])
@login_required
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
    record_version(doc)
    db.session.commit()
    return jsonify({"status": "updated", "id": doc_id})


@app.route('/login', methods=['POST'])
def login():
    """Войти в систему."""
    data = request.json if request.is_json else request.form
    username = data.get("username")
    password = data.get("password")
    user = User.query.filter_by(username=username, password=password).first()
    if user is None:
        return jsonify({"error": "invalid credentials"}), 401
    login_user(user)
    if request.is_json:
        return jsonify({"status": "logged_in"})
    return redirect(url_for("index"))


@app.route('/logout')
@login_required
def logout():
    """Выйти из системы."""
    logout_user()
    return redirect(url_for("index"))


@app.route('/documents/<doc_id>', methods=['DELETE'])
@login_required
def delete_document(doc_id):
    """Удалить документ."""
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({"error": "not found"}), 404
    record_version(doc)
    db.session.delete(doc)
    db.session.commit()
    return jsonify({"status": "deleted", "id": doc_id})


@app.route('/users/<int:user_id>', methods=['DELETE'])
@login_required
def delete_user(user_id):
    """Удалить пользователя."""
    user = User.query.get(user_id)
    if user is None:
        return jsonify({"error": "not found"}), 404
    db.session.delete(user)
    db.session.commit()
    return jsonify({"status": "deleted", "id": user_id})


@app.route('/documents/<doc_id>/status', methods=['POST'])
@login_required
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
    record_version(doc)
    db.session.commit()
    return jsonify({"status": "updated", "id": doc_id})


@app.route('/documents/<doc_id>/versions', methods=['GET'])
@login_required
def list_versions(doc_id):
    """Получить историю изменений документа."""
    versions = (
        DocumentVersion.query.filter_by(document_id=doc_id)
        .order_by(DocumentVersion.id)
        .all()
    )
    data = [
        {
            "content": v.content,
            "status": v.status,
            "timestamp": v.timestamp,
        }
        for v in versions
    ]
    return jsonify(data)

if __name__ == '__main__':
    app.run(debug=True)
