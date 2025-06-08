from datetime import datetime
from . import db, login_manager
from flask_login import UserMixin


class SmtpSettings(db.Model):
    """Настройки SMTP для отправки уведомлений."""

    id = db.Column(db.Integer, primary_key=True)
    server = db.Column(db.String, default="localhost")
    port = db.Column(db.Integer, default=25)
    username = db.Column(db.String)
    password = db.Column(db.String)
    use_tls = db.Column(db.Boolean, default=False)
    use_ssl = db.Column(db.Boolean, default=False)
    admin_email = db.Column(db.String)


class AppSettings(db.Model):
    """Общие настройки приложения."""

    id = db.Column(db.Integer, primary_key=True)
    rate_limit_login = db.Column(db.String, default="5/minute")
    recaptcha_public_key = db.Column(db.String)
    recaptcha_private_key = db.Column(db.String)


@login_manager.user_loader
def load_user(user_id: str):
    return User.query.get(int(user_id))


class Document(db.Model):
    """Модель документа."""

    id = db.Column(db.String, primary_key=True)
    content = db.Column(db.Text, default="")
    status = db.Column(db.String, default="draft")
    category = db.Column(db.String, default="Общий")
    organization_id = db.Column(db.Integer, db.ForeignKey("organization.id"))
    organization = db.relationship("Organization")
    route_id = db.Column(db.Integer, db.ForeignKey("approval_route.id"))
    route = db.relationship("ApprovalRoute")
    step = db.Column(db.Integer, default=0)
    created_at = db.Column(db.String)
    updated_at = db.Column(db.String)
    file_name = db.Column(db.String)
    comments = db.relationship("Comment", backref="document", cascade="all, delete-orphan")


class User(UserMixin, db.Model):
    """Модель пользователя с ролью и хешированным паролем."""

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String, default="viewer")
    first_name = db.Column(db.String(120))
    last_name = db.Column(db.String(120))
    email = db.Column(db.String(120))
    notify = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    is_staff = db.Column(db.Boolean, default=False)
    last_login = db.Column(db.String)
    date_joined = db.Column(db.String, default=lambda: datetime.utcnow().isoformat())
    person_id = db.Column(db.Integer, db.ForeignKey("person.id"))
    person = db.relationship("Person", backref=db.backref("user", uselist=False))

    def set_password(self, password: str) -> None:
        """Установить пароль, сохранив его хеш."""
        from werkzeug.security import generate_password_hash

        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Проверить пароль."""
        from werkzeug.security import check_password_hash

        return check_password_hash(self.password_hash, password)


class DocumentVersion(db.Model):
    """Версия документа."""

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String, db.ForeignKey("document.id"), nullable=False)
    content = db.Column(db.Text)
    status = db.Column(db.String)
    category = db.Column(db.String)
    organization_id = db.Column(db.Integer)
    file_name = db.Column(db.String)
    route_id = db.Column(db.Integer)
    step = db.Column(db.Integer)
    timestamp = db.Column(db.String)


class DocumentEvent(db.Model):
    """События над документом."""

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String, db.ForeignKey("document.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    action = db.Column(db.String)
    reason = db.Column(db.String)
    timestamp = db.Column(db.String)


def record_version(doc: Document):
    ver = DocumentVersion(
        document_id=doc.id,
        content=doc.content,
        status=doc.status,
        category=doc.category,
        organization_id=doc.organization_id,
        file_name=doc.file_name,
        route_id=doc.route_id,
        step=doc.step,
        timestamp=datetime.utcnow().isoformat(),
    )
    db.session.add(ver)


def record_event(doc_id: str, user_id: int | None, action: str, reason: str | None = None):
    ev = DocumentEvent(
        document_id=doc_id,
        user_id=user_id,
        action=action,
        reason=reason,
        timestamp=datetime.utcnow().isoformat(),
    )
    db.session.add(ev)


class Comment(db.Model):
    """Комментарий к документу."""

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String, db.ForeignKey("document.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    user = db.relationship("User")
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.String)


class Organization(db.Model):
    """Организация-владелец документов."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    default_route_id = db.Column(db.Integer, db.ForeignKey("approval_route.id"))
    default_route = db.relationship("ApprovalRoute")

    def __repr__(self) -> str:  # pragma: no cover - представление для отладки
        return f"<Org {self.name}>"


class ApprovalRoute(db.Model):
    """Маршрут согласования."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    steps = db.Column(db.Text, default="")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Route {self.name}>"

class Contract(db.Model):
    """Данные договора."""

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.String, db.ForeignKey("document.id"))
    company_id = db.Column(db.Integer, db.ForeignKey("organization.id"))
    counterparty = db.Column(db.String)
    number = db.Column(db.String)
    object_info = db.Column(db.String)
    city = db.Column(db.String)
    address = db.Column(db.String)
    monthly_amount = db.Column(db.String)
    to_os = db.Column(db.Boolean, default=False)
    to_ps = db.Column(db.Boolean, default=False)
    to_svn = db.Column(db.Boolean, default=False)
    to_scud = db.Column(db.Boolean, default=False)
    monitor_os = db.Column(db.Boolean, default=False)
    monitor_ps = db.Column(db.Boolean, default=False)
    kts = db.Column(db.Boolean, default=False)
    gbr = db.Column(db.Boolean, default=False)
    guard = db.Column(db.Boolean, default=False)
    rent = db.Column(db.Boolean, default=False)
    installation = db.Column(db.Boolean, default=False)
    other_services = db.Column(db.Boolean, default=False)
    comment = db.Column(db.Text)
    signed_date = db.Column(db.String)
    end_date = db.Column(db.String)
    file_name = db.Column(db.String)
    document = db.relationship("Document")
    company = db.relationship("Organization")





class Template(db.Model):
    """Шаблон документа."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    content = db.Column(db.Text, nullable=False)


class PersonCompany(db.Model):
    """Связь сотрудника и организации."""

    __tablename__ = 'person_company'
    person_id = db.Column(db.Integer, db.ForeignKey('person.id'), primary_key=True)
    organization_id = db.Column(db.Integer, db.ForeignKey('organization.id'), primary_key=True)


class Person(db.Model):
    """Сотрудник компании."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    login = db.Column(db.String(80), unique=True)
    position = db.Column(db.String(120))
    signature = db.Column(db.String(120))
    department = db.Column(db.String(20), default="none")
    companies = db.relationship(
        'Organization',
        secondary='person_company',
        backref=db.backref('persons', lazy='dynamic'),
    )


class Addendum(db.Model):
    """Дополнительное соглашение к договору."""

    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    number = db.Column(db.String)
    signed_date = db.Column(db.String)
    comment = db.Column(db.Text)
    file_name = db.Column(db.String)
    contract = db.relationship('Contract', backref=db.backref('addendums', cascade='all, delete-orphan'))


class Termination(db.Model):
    """Расторжение договора."""

    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    date = db.Column(db.String)
    reason = db.Column(db.Text)
    file_name = db.Column(db.String)
    contract = db.relationship('Contract', backref=db.backref('terminations', cascade='all, delete-orphan'))

