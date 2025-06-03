from datetime import datetime
from . import db, login_manager
from flask_login import UserMixin


@login_manager.user_loader
def load_user(user_id: str):
    return User.query.get(int(user_id))


class Document(db.Model):
    """Модель документа."""

    id = db.Column(db.String, primary_key=True)
    content = db.Column(db.Text, default="")
    status = db.Column(db.String, default="draft")
    created_at = db.Column(db.String)
    updated_at = db.Column(db.String)


class User(UserMixin, db.Model):
    """Модель пользователя с ролью."""

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String, default="viewer")


class DocumentVersion(db.Model):
    """Версия документа."""

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String, db.ForeignKey("document.id"), nullable=False)
    content = db.Column(db.Text)
    status = db.Column(db.String)
    timestamp = db.Column(db.String)


class DocumentEvent(db.Model):
    """События над документом."""

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String, db.ForeignKey("document.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    action = db.Column(db.String)
    timestamp = db.Column(db.String)


def record_version(doc: Document):
    ver = DocumentVersion(
        document_id=doc.id,
        content=doc.content,
        status=doc.status,
        timestamp=datetime.utcnow().isoformat(),
    )
    db.session.add(ver)


def record_event(doc_id: str, user_id: int | None, action: str):
    ev = DocumentEvent(
        document_id=doc_id,
        user_id=user_id,
        action=action,
        timestamp=datetime.utcnow().isoformat(),
    )
    db.session.add(ev)
