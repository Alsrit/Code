import os
import uuid
from flask import (
    Blueprint,
    request,
    jsonify,
    render_template,
    redirect,
    url_for,
    current_app,
    send_from_directory,
    flash,
    abort,
)
from flask_login import login_user, login_required, logout_user, current_user
from functools import wraps
from flask_mail import Message
from . import mail
from werkzeug.utils import secure_filename
import time
from sqlalchemy import or_
from .models import (
    db,
    Document,
    Organization,
    User,
    DocumentVersion,
    DocumentEvent,
    Comment,
    ApprovalRoute,
    Contract,
    Addendum,
    Termination,
    Template,
    Person,
    PersonCompany,
    SmtpSettings,
    AppSettings,
    record_version,
    record_event,
)
from datetime import datetime

bp = Blueprint('docflow', __name__)

# Русские подписи для статусов
STATUS_LABELS = {
    'draft': 'Черновик',
    'review': 'На проверке',
    'approved': 'Согласован',
    'rejected': 'Отклонён',
    'archived': 'Архив',
}

# Подписи ролей
ROLE_LABELS = {
    'viewer': 'Читатель',
    'editor': 'Редактор',
    'admin': 'Администратор',
    'technical1': 'Технический 1',
    'technical2': 'Технический 2',
    'technical3': 'Технический 3',
    'juridical': 'Юридический отдел',
    'economic': 'Экономический отдел',
    'director': 'Директор',
    'accountant': 'Бухгалтер',
}


# Справочник отделов для сотрудников
DEPARTMENTS = [
    ('none', 'Без статуса'),
    ('juridical', 'Юридический'),
    ('technical1', 'Технический 1'),
    ('technical2', 'Технический 2'),
    ('technical3', 'Технический 3'),
    ('economic', 'Экономический'),
    ('chief', 'Начальник подразделения'),
]

def department_label(value: str) -> str:
    for code, label in DEPARTMENTS:
        if code == value:
            return label
    return value


def status_label(value: str) -> str:
    """Возвратить русское название статуса."""
    return STATUS_LABELS.get(value, value)


def role_label(value: str) -> str:
    """Возвратить русское название роли."""
    return ROLE_LABELS.get(value, value)


def role_required(*roles):
    """Декоратор для проверки роли пользователя."""

    def decorator(func):
        @login_required
        @wraps(func)
        def wrapper(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return func(*args, **kwargs)

        return wrapper

    return decorator


bp.add_app_template_filter(status_label, name="status_label")
bp.add_app_template_filter(role_label, name="role_label")

# Разрешённое расширение файлов
ALLOWED_EXTENSIONS = {"pdf"}


def allowed_file(filename: str) -> bool:
    """Проверить, что файл имеет допустимое расширение."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_uploaded(file, doc_id: str, org_id: int | None) -> str:
    """Сохранить загруженный файл в подпапке организации."""
    ext = os.path.splitext(file.filename)[1]
    unique = f"{doc_id}_{int(time.time())}{ext}"
    filename = secure_filename(unique)
    folder = current_app.config["UPLOAD_FOLDER"]
    if org_id:
        folder = os.path.join(folder, str(org_id))
        os.makedirs(folder, exist_ok=True)
        stored = os.path.join(str(org_id), filename)
    else:
        stored = filename
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], stored)
    file.save(path)
    return stored


def remove_file(filename: str) -> None:
    """Удалить файл из каталога загрузок."""
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    if os.path.exists(path):
        os.remove(path)


def parse_steps(raw: str) -> list[tuple[str | None, str]]:
    """Разобрать строку маршрута на пары (роль, описание)."""
    result = []
    for part in raw.replace('\n', ',').split(','):
        part = part.strip()
        if not part:
            continue
        if ':' in part:
            role, text = part.split(':', 1)
            result.append((role.strip(), text.strip()))
        else:
            result.append((None, part))
    return result


@bp.route('/files/<path:filename>')
@login_required
def download_file(filename):
    """Выдать загруженный файл."""
    return send_from_directory(current_app.config['UPLOAD_FOLDER'], filename)

# Категории документов, используемые в меню
CATEGORIES = ["Договор", "Согласование", "Общий"]
STATUSES = ["draft", "review", "approved", "rejected", "archived"]


def notify(subject: str, body: str):
    """Отправить уведомления всем получателям."""
    from .models import User, SmtpSettings

    settings = SmtpSettings.query.first()
    recipients = []
    if settings and settings.admin_email:
        recipients.append(settings.admin_email)
    recipients += [u.email for u in User.query.filter_by(notify=True).all() if u.email]
    if not recipients or not current_app.config.get("MAIL_SERVER"):
        return
    msg = Message(subject=subject, recipients=recipients, body=body)
    try:
        mail.send(msg)
    except Exception:
        flash('Не удалось отправить уведомление', 'danger')


@bp.route('/menu')
@login_required
def menu_page():
    """Главное меню после входа."""
    return render_template('menu.html', categories=CATEGORIES, user=current_user)


@bp.route('/approvals')
@login_required
def approvals_page():
    """Документы, ожидающие моего согласования."""
    docs = []
    query = Document.query.join(ApprovalRoute, Document.route_id == ApprovalRoute.id)
    for doc in query.all():
        steps = parse_steps(doc.route.steps)
        if doc.step < len(steps):
            role, _ = steps[doc.step]
            if current_user.role == 'admin' or role == current_user.role:
                docs.append(doc)
    return render_template(
        'approvals.html',
        docs=docs,
        categories=CATEGORIES,
        user=current_user,
    )


@bp.route('/')
def index():
    """Показать список документов или перенаправить на вход."""
    if not current_user.is_authenticated:
        return redirect(url_for('docflow.login'))
    category = request.args.get('category')
    status = request.args.get('status')
    search = request.args.get('q')
    page = int(request.args.get('page', '1'))
    per_page = int(request.args.get('per_page', '20'))
    query = Document.query
    if category:
        query = query.filter_by(category=category)
    if status and status in STATUSES:
        query = query.filter_by(status=status)
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Document.id.like(pattern), Document.content.like(pattern)))
    pagination = query.order_by(Document.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    docs = pagination.items
    doc_ids = [d.id for d in Document.query.order_by(Document.id.desc()).limit(20)]
    user = current_user if current_user.is_authenticated else None
    return render_template(
        'index.html',
        docs=docs,
        doc_ids=doc_ids,
        pagination=pagination,
        user=user,
        category=category,
        status=status,
        categories=CATEGORIES,
        search=search,
        statuses=STATUSES,
    )


@bp.route('/documents/<doc_id>/view')
@login_required
def view_document_page(doc_id: str):
    """Подробный просмотр документа, версий и событий."""
    doc = Document.query.get(doc_id)
    if doc is None:
        abort(404)
    versions = (
        DocumentVersion.query
        .filter_by(document_id=doc_id)
        .order_by(DocumentVersion.id.desc())
        .all()
    )
    events = (
        db.session.query(DocumentEvent, User.username)
        .outerjoin(User, User.id == DocumentEvent.user_id)
        .filter(DocumentEvent.document_id == doc_id)
        .order_by(DocumentEvent.id.desc())
        .all()
    )
    comments = (
        db.session.query(Comment, User.username)
        .outerjoin(User, User.id == Comment.user_id)
        .filter(Comment.document_id == doc_id)
        .order_by(Comment.id.desc())
        .all()
    )
    return render_template(
        'detail.html',
        doc=doc,
        versions=versions,
        events=events,
        comments=comments,
        steps=parse_steps(doc.route.steps) if doc.route else [],
        categories=CATEGORIES,
        user=current_user,
    )


@bp.route('/documents/<doc_id>/comment', methods=['POST'])
@login_required
def add_comment(doc_id):
    """Добавить комментарий к документу."""
    doc = Document.query.get(doc_id)
    if doc is None:
        abort(404)
    content = request.form.get('content')
    action = request.form.get('action')
    if not content:
        return 'Текст обязателен', 400
    comment = Comment(
        document_id=doc_id,
        user_id=current_user.id,
        content=content,
        timestamp=datetime.utcnow().isoformat(),
    )
    db.session.add(comment)
    record_event(doc_id, current_user.id, 'comment')
    if action == 'approve' and doc.route:
        steps = parse_steps(doc.route.steps)
        if doc.step < len(steps):
            step_role, _ = steps[doc.step]
            if step_role and current_user.role in (step_role, 'admin'):
                doc.step += 1
                if doc.step >= len(steps):
                    doc.status = 'approved'
                record_version(doc)
                record_event(doc_id, current_user.id, 'next step')
    db.session.commit()
    notify('Комментарий', f'Добавлен комментарий к документу {doc_id}')
    return redirect(url_for('docflow.view_document_page', doc_id=doc_id))


@bp.route('/documents/<doc_id>/next', methods=['POST'])
@role_required('editor', 'admin')
def next_step(doc_id):
    """Перейти к следующему шагу маршрута."""
    doc = Document.query.get(doc_id)
    if doc is None or not doc.route:
        abort(404)
    steps = parse_steps(doc.route.steps)
    if doc.step < len(steps):
        step_role, _ = steps[doc.step]
        if step_role and current_user.role not in ('admin', step_role):
            abort(403)
        doc.step += 1
        if doc.step >= len(steps):
            doc.status = 'approved'
        record_version(doc)
        record_event(doc_id, current_user.id, 'next step')
        db.session.commit()
    return redirect(url_for('docflow.view_document_page', doc_id=doc_id))


@bp.route('/documents/new', methods=['GET', 'POST'])
@role_required('editor', 'admin')
def new_document_page():
    if request.method == 'POST':
        doc_id = request.form.get('id')
        if not doc_id:
            doc_id = str(uuid.uuid4())
        content = request.form.get('content', '')
        category = request.form.get('category', 'Общий')
        organization_id = request.form.get('organization')
        status = request.form.get('status', 'draft')
        template_id = request.form.get('template')
        route_id = request.form.get('route')
        file = request.files.get('file')
        now = datetime.utcnow().isoformat()
        if template_id:
            tmpl = Template.query.get(template_id)
            if tmpl:
                org = Organization.query.get(organization_id) if organization_id else None
                repl = {
                    '{organization}': org.name if org else '',
                    '{date}': datetime.utcnow().strftime('%d.%m.%Y'),
                }
                content = tmpl.content
                for k, v in repl.items():
                    content = content.replace(k, v)
        if not route_id and organization_id:
            org = Organization.query.get(organization_id)
            if org and org.default_route_id:
                route_id = str(org.default_route_id)
        doc = Document(
            id=doc_id,
            content=content,
            status=status if status in STATUSES else 'draft',
            category=category,
            organization_id=organization_id,
            route_id=route_id,
            step=0,
            created_at=now,
            updated_at=now,
        )
        if file and file.filename:
            if not allowed_file(file.filename):
                flash('Недопустимый тип файла', 'danger')
                return redirect(request.referrer or url_for('docflow.index'))
            filename = save_uploaded(file, doc_id, organization_id)
            doc.file_name = filename
        db.session.add(doc)
        record_version(doc)
        record_event(doc_id, current_user.id, 'create')
        db.session.commit()
        notify('Создан документ', f'Создан документ {doc_id}')
        return redirect(url_for('docflow.index'))
    orgs = Organization.query.all()
    templates = Template.query.all()
    routes = ApprovalRoute.query.all()
    return render_template('create.html', orgs=orgs, routes=routes, templates=templates, categories=CATEGORIES, statuses=STATUSES)


@bp.route('/documents/<doc_id>/edit', methods=['GET', 'POST'])
@role_required('editor', 'admin')
def edit_document_page(doc_id):
    doc = Document.query.get(doc_id)
    if doc is None:
        abort(404)
    if request.method == 'POST':
        doc.content = request.form.get('content', doc.content)
        doc.category = request.form.get('category', doc.category)
        doc.organization_id = request.form.get('organization', doc.organization_id)
        doc.route_id = request.form.get('route', doc.route_id)
        file = request.files.get('file')
        if file and file.filename:
            if not allowed_file(file.filename):
                flash('Недопустимый тип файла', 'danger')
                return redirect(request.referrer or url_for('docflow.index'))
            if doc.file_name:
                remove_file(doc.file_name)
            filename = save_uploaded(file, doc_id, doc.organization_id)
            doc.file_name = filename
        status = request.form.get('status', doc.status)
        if status in STATUSES:
            doc.status = status
        doc.updated_at = datetime.utcnow().isoformat()
        reason = request.form.get('reason') if current_user.role == 'admin' else None
        record_version(doc)
        record_event(doc.id, current_user.id, 'update', reason)
        db.session.commit()
        notify('Обновлён документ', f'Документ {doc.id} изменён')
        return redirect(url_for('docflow.index'))
    orgs = Organization.query.all()
    routes = ApprovalRoute.query.all()
    return render_template('edit.html', doc=doc, orgs=orgs, routes=routes, categories=CATEGORIES, statuses=STATUSES)


@bp.route('/documents/<doc_id>/delete', methods=['POST'])
@role_required('editor', 'admin')
def delete_document_page(doc_id):
    doc = Document.query.get(doc_id)
    if doc is not None:
        reason = request.form.get('reason') if current_user.role == 'admin' else None
        record_version(doc)
        record_event(doc_id, current_user.id, 'delete', reason)
        if doc.file_name:
            remove_file(doc.file_name)
        db.session.delete(doc)
        db.session.commit()
        notify('Удалён документ', f'Документ {doc_id} удалён')
    return redirect(url_for('docflow.menu_page'))


@bp.route('/documents', methods=['GET'])
def list_documents():
    meta = [
        {
            'id': doc.id,
            'file_name': doc.file_name,
            'status': doc.status,
            'created_at': doc.created_at,
            'updated_at': doc.updated_at,
        }
        for doc in Document.query.all()
    ]
    return jsonify(meta)


@bp.route('/documents.csv')
@login_required
def export_documents_csv():
    """Экспорт списка документов в CSV."""
    from io import StringIO
    import csv

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['id', 'category', 'status', 'created_at'])
    for doc in Document.query.all():
        writer.writerow([doc.id, doc.category, doc.status, doc.created_at])
    resp = current_app.response_class(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename="documents.csv"'},
    )
    return resp


@bp.route('/documents/<doc_id>', methods=['GET'])
def get_document(doc_id):
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({'error': 'не найдено'}), 404
    return jsonify({
        'id': doc.id,
        'content': doc.content,
        'file_name': doc.file_name,
        'status': doc.status,
        'created_at': doc.created_at,
        'updated_at': doc.updated_at,
    })


@bp.route('/documents', methods=['POST'])
@login_required
def add_document():
    data = request.json or {}
    doc_id = data.get('id')
    content = data.get('content', '')
    if not doc_id:
        return jsonify({'error': 'id required'}), 400
    now = datetime.utcnow().isoformat()
    doc = Document(id=doc_id, content=content, status='draft', created_at=now, updated_at=now)
    db.session.add(doc)
    record_version(doc)
    record_event(doc_id, current_user.id, 'create')
    db.session.commit()
    notify('Создан документ', f'Создан документ {doc_id}')
    return jsonify({'status': 'created', 'id': doc_id}), 201


@bp.route('/documents/<doc_id>', methods=['PUT'])
@login_required
def update_document(doc_id):
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({'error': 'не найдено'}), 404
    data = request.json or {}
    content = data.get('content')
    if content is not None:
        doc.content = content
    doc.updated_at = datetime.utcnow().isoformat()
    reason = data.get('reason') if current_user.role == 'admin' else None
    record_version(doc)
    record_event(doc_id, current_user.id, 'update', reason)
    db.session.commit()
    notify('Обновлён документ', f'Документ {doc_id} изменён')
    return jsonify({'status': 'updated', 'id': doc_id})


@bp.route('/documents/<doc_id>', methods=['DELETE'])
@login_required
def delete_document(doc_id):
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({'error': 'не найдено'}), 404
    reason = request.json.get('reason') if request.is_json and current_user.role == 'admin' else None
    record_version(doc)
    record_event(doc_id, current_user.id, 'delete', reason)
    if doc.file_name:
        remove_file(doc.file_name)
    db.session.delete(doc)
    db.session.commit()
    notify('Удалён документ', f'Документ {doc_id} удалён')
    return jsonify({'status': 'deleted', 'id': doc_id})


@bp.route('/documents/<doc_id>/status', methods=['POST'])
@login_required
def update_status(doc_id):
    doc = Document.query.get(doc_id)
    if doc is None:
        return jsonify({'error': 'не найдено'}), 404
    data = request.json or {}
    status = data.get('status')
    if status not in STATUSES:
        return jsonify({'error': 'недопустимый статус'}), 400
    doc.status = status
    doc.updated_at = datetime.utcnow().isoformat()
    record_version(doc)
    record_event(doc_id, current_user.id, 'status:' + status)
    db.session.commit()
    notify('Изменён статус', f'Документ {doc_id} теперь {status}')
    return jsonify({'status': 'updated', 'id': doc_id})


@bp.route('/documents/<doc_id>/versions', methods=['GET'])
@login_required
def list_versions(doc_id):
    versions = DocumentVersion.query.filter_by(document_id=doc_id).order_by(DocumentVersion.id).all()
    data = [
        {
            'content': v.content,
            'status': v.status,
            'timestamp': v.timestamp,
        }
        for v in versions
    ]
    return jsonify(data)


@bp.route('/users', methods=['POST'])
@login_required
def add_user():
    if current_user.role != 'admin':
        return jsonify({'error': 'forbidden'}), 403
    data = request.json or {}
    username = data.get('username')
    password = data.get('password')
    role = data.get('role', 'viewer')
    if not username or not password:
        return jsonify({'error': 'username and password required'}), 400
    if User.query.filter_by(username=username).first():
        return jsonify({'error': 'exists'}), 400
    user = User(username=username, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify({'status': 'created', 'id': user.id}), 201


@bp.route('/users/<int:user_id>', methods=['DELETE'])
@login_required
def delete_user(user_id):
    if current_user.role != 'admin':
        return jsonify({'error': 'forbidden'}), 403
    user = User.query.get(user_id)
    if user is None:
        return jsonify({'error': 'не найдено'}), 404
    db.session.delete(user)
    db.session.commit()
    return jsonify({'status': 'deleted', 'id': user_id})


@bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        site_key = current_app.config.get('RECAPTCHA_PUBLIC_KEY')
        return render_template('login.html', site_key=site_key)

    data = request.json if request.is_json else request.form
    if not request.is_json and current_app.config.get('RECAPTCHA_PRIVATE_KEY'):
        import requests

        secret = current_app.config['RECAPTCHA_PRIVATE_KEY']
        token = data.get('g-recaptcha-response')
        ok = False
        if token:
            try:
                resp = requests.post(
                    'https://www.google.com/recaptcha/api/siteverify',
                    data={'secret': secret, 'response': token},
                    timeout=5,
                )
                ok = resp.json().get('success', False)
            except Exception:
                ok = False
        if not ok:
            site_key = current_app.config.get('RECAPTCHA_PUBLIC_KEY')
            return render_template('login.html', site_key=site_key, error='Подтвердите, что вы не робот')

    username = data.get('username')
    password = data.get('password')
    user = User.query.filter_by(username=username).first()
    if user and not user.check_password(password):
        user = None
    if user is None:
        if request.is_json:
            return jsonify({'error': 'неверные данные'}), 401
        site_key = current_app.config.get('RECAPTCHA_PUBLIC_KEY')
        return render_template('login.html', site_key=site_key, error='Неверные данные')
    login_user(user, remember=bool(data.get('remember')))
    user.last_login = datetime.utcnow().isoformat()
    db.session.commit()
    if request.is_json:
        return jsonify({'status': 'logged_in'})
    resp = redirect(url_for('docflow.menu_page'))
    resp.set_cookie('last_user', user.username, max_age=60 * 60 * 24 * 30)
    return resp


@bp.route('/logout')
@login_required
def logout():
    """Выйти из системы и вернуть на страницу входа."""
    logout_user()
    flash('Вы вышли из системы', 'info')
    return redirect(url_for('docflow.login'))


@bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile_page():
    """Настройки уведомлений пользователя."""
    if request.method == 'POST':
        current_user.email = request.form.get('email')
        current_user.notify = bool(request.form.get('notify'))
        db.session.commit()
        flash('Профиль обновлён', 'success')
    return render_template('profile.html', categories=CATEGORIES, user=current_user)


@bp.route('/admin', methods=['GET', 'POST'])
@login_required
def admin_page():
    if current_user.role != 'admin':
        abort(403)
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        email = request.form.get('email')
        first_name = request.form.get('first_name')
        last_name = request.form.get('last_name')
        role = request.form.get('role', 'viewer')
        person_id = request.form.get('person_id')
        is_active = bool(request.form.get('is_active'))
        if username and password and not User.query.filter_by(username=username).first():
            user = User(
                username=username,
                role=role,
                email=email,
                first_name=first_name,
                last_name=last_name,
                is_active=is_active,
            )
            if person_id:
                user.person_id = int(person_id)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            notify('Добавлен пользователь', f'Пользователь {username} создан')
    users = User.query.all()
    persons = Person.query.all()
    return render_template('admin.html', users=users, persons=persons, categories=CATEGORIES)


@bp.route('/smtp', methods=['GET', 'POST'])
@login_required
def smtp_page():
    """Настройки SMTP и проверка отправки."""
    if current_user.role != 'admin':
        abort(403)
    settings = SmtpSettings.query.first()
    if request.method == 'POST':
        if not settings:
            settings = SmtpSettings()
            db.session.add(settings)
        settings.server = request.form.get('server') or 'localhost'
        settings.port = int(request.form.get('port') or 25)
        settings.username = request.form.get('username') or None
        settings.password = request.form.get('password') or None
        settings.use_tls = bool(request.form.get('use_tls'))
        settings.use_ssl = bool(request.form.get('use_ssl'))
        settings.admin_email = request.form.get('admin_email') or None
        db.session.commit()
        current_app.config.update(
            MAIL_SERVER=settings.server,
            MAIL_PORT=settings.port,
            MAIL_USERNAME=settings.username,
            MAIL_PASSWORD=settings.password,
            MAIL_USE_TLS=settings.use_tls,
            MAIL_USE_SSL=settings.use_ssl,
            ADMIN_EMAIL=settings.admin_email,
        )
        if request.form.get('test'):
            try:
                msg = Message('Проверка SMTP', recipients=[settings.admin_email], body='Тестовое сообщение')
                mail.send(msg)
                flash('Тестовое письмо отправлено', 'success')
            except Exception:
                flash('Не удалось отправить письмо', 'danger')
        else:
            flash('Настройки сохранены', 'success')
    return render_template('smtp.html', settings=settings, categories=CATEGORIES)


@bp.route('/settings', methods=['GET', 'POST'])
@login_required
def settings_page():
    """Общие настройки приложения."""
    if current_user.role != 'admin':
        abort(403)
    settings = AppSettings.query.first()
    if request.method == 'POST':
        if not settings:
            settings = AppSettings()
            db.session.add(settings)
        settings.rate_limit_login = request.form.get('rate_limit_login') or '5/minute'
        settings.recaptcha_public_key = request.form.get('recaptcha_public_key') or None
        settings.recaptcha_private_key = request.form.get('recaptcha_private_key') or None
        db.session.commit()
        current_app.config.update(
            RATE_LIMIT_LOGIN=settings.rate_limit_login,
            RECAPTCHA_PUBLIC_KEY=settings.recaptcha_public_key,
            RECAPTCHA_PRIVATE_KEY=settings.recaptcha_private_key,
        )
        flash('Настройки сохранены', 'success')
    return render_template('settings.html', settings=settings, categories=CATEGORIES)


@bp.route('/admin/delete/<int:user_id>', methods=['POST'])
@login_required
def delete_user_page(user_id):
    if current_user.role != 'admin':
        abort(403)
    user = User.query.get(user_id)
    if user:
        db.session.delete(user)
        db.session.commit()
        notify('Удалён пользователь', f'Пользователь {user.username} удалён')
    return redirect(url_for('docflow.admin_page'))


@bp.route('/admin/edit/<int:user_id>', methods=['GET', 'POST'])
@login_required
def edit_user_page(user_id):
    """Редактирование существующего пользователя."""
    if current_user.role != 'admin':
        abort(403)
    user = User.query.get_or_404(user_id)
    if request.method == 'POST':
        user.email = request.form.get('email') or None
        user.first_name = request.form.get('first_name') or None
        user.last_name = request.form.get('last_name') or None
        user.is_active = bool(request.form.get('is_active'))
        user.role = request.form.get('role', user.role)
        person_id = request.form.get('person_id')
        user.person_id = int(person_id) if person_id else None
        password = request.form.get('password')
        if password:
            user.set_password(password)
        db.session.commit()
        flash('Пользователь обновлён', 'success')
        return redirect(url_for('docflow.admin_page'))
    persons = Person.query.all()
    return render_template('user_edit.html', u=user, persons=persons, categories=CATEGORIES)


@bp.route('/organizations', methods=['GET', 'POST'])
@login_required
def organizations_page():
    """Просмотр и добавление организаций."""
    if current_user.role != 'admin':
        abort(403)
    routes = ApprovalRoute.query.all()
    if request.method == 'POST':
        org_id = request.form.get('org_id')
        route_id = request.form.get('route') or None
        name = request.form.get('name')
        if org_id:
            org = Organization.query.get(int(org_id))
            if org:
                org.default_route_id = int(route_id) if route_id else None
                db.session.commit()
        elif name and not Organization.query.filter_by(name=name).first():
            org = Organization(name=name, default_route_id=route_id)
            db.session.add(org)
            db.session.commit()
    orgs = Organization.query.all()
    return render_template(
        'organizations.html', orgs=orgs, routes=routes, categories=CATEGORIES
    )


@bp.route('/organizations/delete/<int:org_id>', methods=['POST'])
@login_required
def delete_organization(org_id):
    if current_user.role != 'admin':
        abort(403)
    org = Organization.query.get(org_id)
    if org:
        db.session.delete(org)
        db.session.commit()
    return redirect(url_for('docflow.organizations_page'))


@bp.route('/organizations/<int:org_id>/default_route')
@login_required
def organization_default_route(org_id: int):
    """Вернуть маршрут по умолчанию для организации."""
    org = Organization.query.get(org_id)
    if org and org.default_route:
        return jsonify({
            'route_id': org.default_route.id,
            'route_name': org.default_route.name,
        })
    return jsonify({'route_id': None})


@bp.route('/routes', methods=['GET', 'POST'])
@login_required
def routes_page():
    """Просмотр и добавление маршрутов согласования."""
    if current_user.role != 'admin':
        abort(403)
    if request.method == 'POST':
        name = request.form.get('name')
        roles = request.form.getlist('role[]')
        labels = request.form.getlist('label[]')
        pairs = []
        for r, l in zip(roles, labels):
            l = l.strip()
            if l:
                pairs.append(f"{r}:{l}")
        steps = "\n".join(pairs)
        if name and not ApprovalRoute.query.filter_by(name=name).first():
            route = ApprovalRoute(name=name, steps=steps)
            db.session.add(route)
            db.session.commit()
    routes = ApprovalRoute.query.all()
    return render_template('routes.html', routes=routes, categories=CATEGORIES, roles=ROLE_LABELS)


@bp.route('/routes/delete/<int:route_id>', methods=['POST'])
@login_required
def delete_route(route_id):
    if current_user.role != 'admin':
        abort(403)
    route = ApprovalRoute.query.get(route_id)
    if route:
        db.session.delete(route)
        db.session.commit()
    return redirect(url_for('docflow.routes_page'))




@bp.route('/templates', methods=['GET', 'POST'])
@login_required
def templates_page():
    """Просмотр и добавление шаблонов документов."""
    if current_user.role != 'admin':
        abort(403)
    if request.method == 'POST':
        name = request.form.get('name')
        content = request.form.get('content', '')
        if name and content and not Template.query.filter_by(name=name).first():
            tmpl = Template(name=name, content=content)
            db.session.add(tmpl)
            db.session.commit()
    templates = Template.query.all()
    return render_template('templates.html', templates=templates, categories=CATEGORIES)


@bp.route('/templates/delete/<int:template_id>', methods=['POST'])
@login_required
def delete_template(template_id):
    if current_user.role != 'admin':
        abort(403)
    tmpl = Template.query.get(template_id)
    if tmpl:
        db.session.delete(tmpl)
        db.session.commit()
    return redirect(url_for('docflow.templates_page'))


@bp.route('/persons', methods=['GET', 'POST'])
@login_required
def persons_page():
    """Просмотр и добавление сотрудников."""
    if current_user.role != 'admin':
        abort(403)
    orgs = Organization.query.all()
    if request.method == 'POST':
        name = request.form.get('name')
        login = request.form.get('login')
        position = request.form.get('position')
        signature = request.form.get('signature')
        department = request.form.get('department', 'none')
        company_ids = request.form.getlist('company')
        if name and login and not User.query.filter_by(username=login).first():
            person = Person(
                name=name,
                login=login,
                position=position,
                signature=signature,
                department=department,
            )
            for cid in company_ids:
                org = Organization.query.get(int(cid))
                if org:
                    person.companies.append(org)
            db.session.add(person)
            db.session.commit()
    persons = Person.query.all()
    return render_template(
        'persons.html',
        persons=persons,
        orgs=orgs,
        categories=CATEGORIES,
        departments=DEPARTMENTS,
    )


@bp.route('/persons/delete/<int:person_id>', methods=['POST'])
@login_required
def delete_person(person_id):
    if current_user.role != 'admin':
        abort(403)
    person = Person.query.get(person_id)
    if person:
        db.session.delete(person)
        db.session.commit()
    return redirect(url_for('docflow.persons_page'))


@bp.route('/persons/edit/<int:person_id>', methods=['GET', 'POST'])
@login_required
def edit_person(person_id):
    """Редактирование данных сотрудника."""
    if current_user.role != 'admin':
        abort(403)
    person = Person.query.get_or_404(person_id)
    orgs = Organization.query.all()
    if request.method == 'POST':
        person.name = request.form.get('name', person.name)
        person.login = request.form.get('login', person.login)
        person.position = request.form.get('position')
        person.signature = request.form.get('signature')
        person.department = request.form.get('department', 'none')
        company_ids = request.form.getlist('company')
        person.companies.clear()
        for cid in company_ids:
            org = Organization.query.get(int(cid))
            if org:
                person.companies.append(org)
        db.session.commit()
        return redirect(url_for('docflow.persons_page'))
    return render_template(
        'person_edit.html',
        p=person,
        orgs=orgs,
        departments=DEPARTMENTS,
    )


@bp.route('/dashboard')
@login_required
def dashboard_page():
    """Статистика по документам."""
    status_counts = {
        s: Document.query.filter_by(status=s).count() for s in STATUSES
    }
    category_counts = {
        c: Document.query.filter_by(category=c).count() for c in CATEGORIES
    }
    return render_template(
        'dashboard.html',
        status_counts=status_counts,
        category_counts=category_counts,
        categories=CATEGORIES,
        user=current_user,
    )


@bp.route('/events')
@login_required
def events_page():
    """Журнал действий над документами."""
    if current_user.role != 'admin':
        abort(403)
    action_filter = request.args.get('action')
    doc_filter = request.args.get('document')
    query = db.session.query(DocumentEvent, User.username).outerjoin(User, User.id == DocumentEvent.user_id)
    if action_filter:
        query = query.filter(DocumentEvent.action == action_filter)
    if doc_filter:
        query = query.filter(DocumentEvent.document_id == doc_filter)
    events = query.order_by(DocumentEvent.id.desc()).all()
    actions = [row[0] for row in db.session.query(DocumentEvent.action).distinct()]
    return render_template(
        'events.html',
        events=events,
        actions=actions,
        action_filter=action_filter,
        doc_filter=doc_filter,
        categories=CATEGORIES,
        user=current_user,
    )


@bp.route('/contracts')
@login_required
def contracts_page():
    """Список всех договоров."""
    search = request.args.get('q')
    query = (
        db.session.query(Contract, Document, Organization)
        .join(Document, Contract.document_id == Document.id)
        .outerjoin(Organization, Organization.id == Contract.company_id)
    )
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Contract.number.like(pattern), Contract.counterparty.like(pattern)))
    contracts = query.all()
    return render_template(
        'contracts.html',
        contracts=contracts,
        archived=False,
        categories=CATEGORIES,
        user=current_user,
        search=search,
    )

@bp.route('/contracts/archive')
@login_required
def contracts_archive_page():
    """Архивные договоры."""
    search = request.args.get('q')
    query = (
        db.session.query(Contract, Document, Organization)
        .join(Document, Contract.document_id == Document.id)
        .filter(Document.status == 'archived')
        .outerjoin(Organization, Organization.id == Contract.company_id)
    )
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Contract.number.like(pattern), Contract.counterparty.like(pattern)))
    contracts = query.all()
    return render_template(
        'contracts.html',
        contracts=contracts,
        archived=True,
        categories=CATEGORIES,
        user=current_user,
        search=search,
    )


@bp.route('/contracts/new', methods=['GET', 'POST'])
@role_required('editor', 'admin')
def contract_create_page():
    """Создание нового договора."""
    if request.method == 'POST':
        doc_id = request.form.get('id')
        if not doc_id:
            doc_id = str(uuid.uuid4())
        company_id = request.form.get('company')
        org = Organization.query.get(company_id) if company_id else None
        route_id = str(org.default_route_id) if org and org.default_route_id else None
        counterparty = request.form.get('counterparty')
        number = request.form.get('number')
        object_info = request.form.get('object_info')
        city = request.form.get('city')
        address = request.form.get('address')
        monthly_amount = request.form.get('monthly_amount')
        comment = request.form.get('comment')
        signed_date = request.form.get('signed_date')
        end_date = request.form.get('end_date')
        file = request.files.get('file')
        now = datetime.utcnow().isoformat()
        doc = Document(
            id=doc_id,
            content=comment or '',
            status='draft',
            category='Договор',
            organization_id=company_id,
            route_id=route_id,
            created_at=now,
            updated_at=now,
        )
        if file and file.filename:
            if not allowed_file(file.filename):
                flash('Недопустимый тип файла', 'danger')
                return redirect(request.referrer or url_for('docflow.contracts_page'))
            filename = save_uploaded(file, doc_id, company_id)
            doc.file_name = filename
        db.session.add(doc)
        record_version(doc)
        record_event(doc_id, current_user.id, 'create')
        contract = Contract(
            document_id=doc_id,
            company_id=company_id,
            counterparty=counterparty,
            number=number,
            object_info=object_info,
            city=city,
            address=address,
            monthly_amount=monthly_amount,
            to_os=bool(request.form.get('to_os')),
            to_ps=bool(request.form.get('to_ps')),
            to_svn=bool(request.form.get('to_svn')),
            to_scud=bool(request.form.get('to_scud')),
            monitor_os=bool(request.form.get('monitor_os')),
            monitor_ps=bool(request.form.get('monitor_ps')),
            kts=bool(request.form.get('kts')),
            gbr=bool(request.form.get('gbr')),
            guard=bool(request.form.get('guard')),
            rent=bool(request.form.get('rent')),
            installation=bool(request.form.get('installation')),
            other_services=bool(request.form.get('other_services')),
            comment=comment,
            signed_date=signed_date,
            end_date=end_date,
            file_name=doc.file_name,
        )
        db.session.add(contract)
        db.session.commit()
        notify('Создан договор', f'Договор {doc_id} создан')
        return redirect(url_for('docflow.contracts_page'))
    orgs = Organization.query.all()
    return render_template('contract_create.html', orgs=orgs, categories=CATEGORIES)


@bp.route('/contracts/<int:contract_id>')
@login_required
def contract_detail_page(contract_id):
    """Просмотр одного договора."""
    contract = Contract.query.get(contract_id)
    if contract is None:
        abort(404)
    doc = Document.query.get(contract.document_id)
    steps = parse_steps(doc.route.steps) if doc and doc.route else []
    addendums = Addendum.query.filter_by(contract_id=contract_id).all()
    terminations = Termination.query.filter_by(contract_id=contract_id).all()
    return render_template(
        'contract_detail.html',
        contract=contract,
        doc=doc,
        addendums=addendums,
        terminations=terminations,
        steps=steps,
        categories=CATEGORIES,
        user=current_user,
    )


@bp.route('/contracts/<int:contract_id>/submit', methods=['POST'])
@role_required('editor', 'admin')
def contract_submit_page(contract_id):
    """Отправить договор на согласование."""
    contract = Contract.query.get(contract_id)
    if not contract:
        abort(404)
    doc = Document.query.get(contract.document_id)
    if not doc:
        abort(404)
    if doc.status == 'draft':
        doc.status = 'review'
        record_version(doc)
        record_event(doc.id, current_user.id, 'submit contract')
        db.session.commit()
        notify('Договор отправлен', f'Договор {doc.id} передан на согласование')
    return redirect(url_for('docflow.contract_detail_page', contract_id=contract_id))

@bp.route('/contracts/<int:contract_id>/archive', methods=['POST'])
@role_required('editor', 'admin')
def contract_archive_page(contract_id):
    """Переместить договор в архив."""
    contract = Contract.query.get(contract_id)
    if not contract:
        abort(404)
    doc = Document.query.get(contract.document_id)
    if doc and doc.status != 'archived':
        doc.status = 'archived'
        record_version(doc)
        record_event(doc.id, current_user.id, 'archive contract')
        db.session.commit()
        notify('Архивирование договора', f'Договор {doc.id} перемещён в архив')
    return redirect(url_for('docflow.contract_detail_page', contract_id=contract_id))


@bp.route('/contracts/<int:contract_id>/edit', methods=['GET', 'POST'])
@role_required('editor', 'admin')
def contract_edit_page(contract_id):
    contract = Contract.query.get(contract_id)
    if contract is None:
        abort(404)
    doc = Document.query.get(contract.document_id)
    if request.method == 'POST':
        company_id = request.form.get('company')
        org = Organization.query.get(company_id) if company_id else None
        route_id = str(org.default_route_id) if org and org.default_route_id else doc.route_id
        contract.company_id = company_id
        contract.counterparty = request.form.get('counterparty')
        contract.number = request.form.get('number')
        contract.object_info = request.form.get('object_info')
        contract.city = request.form.get('city')
        contract.address = request.form.get('address')
        contract.monthly_amount = request.form.get('monthly_amount')
        contract.comment = request.form.get('comment')
        contract.signed_date = request.form.get('signed_date')
        contract.end_date = request.form.get('end_date')
        contract.to_os = bool(request.form.get('to_os'))
        contract.to_ps = bool(request.form.get('to_ps'))
        contract.to_svn = bool(request.form.get('to_svn'))
        contract.to_scud = bool(request.form.get('to_scud'))
        contract.monitor_os = bool(request.form.get('monitor_os'))
        contract.monitor_ps = bool(request.form.get('monitor_ps'))
        contract.kts = bool(request.form.get('kts'))
        contract.gbr = bool(request.form.get('gbr'))
        contract.guard = bool(request.form.get('guard'))
        contract.rent = bool(request.form.get('rent'))
        contract.installation = bool(request.form.get('installation'))
        contract.other_services = bool(request.form.get('other_services'))
        file = request.files.get('file')
        if file and file.filename:
            if not allowed_file(file.filename):
                flash('Недопустимый тип файла', 'danger')
                return redirect(request.referrer or url_for('docflow.contracts_page'))
            if doc.file_name:
                remove_file(doc.file_name)
            filename = save_uploaded(file, doc.id, company_id)
            doc.file_name = filename
            contract.file_name = filename
        doc.organization_id = company_id
        doc.route_id = route_id
        doc.updated_at = datetime.utcnow().isoformat()
        contract.document_id = doc.id
        reason = request.form.get('reason') if current_user.role == 'admin' else None
        record_version(doc)
        record_event(doc.id, current_user.id, 'update contract', reason)
        db.session.commit()
        notify('Обновлён договор', f'Договор {doc.id} изменён')
        return redirect(url_for('docflow.contracts_page'))
    orgs = Organization.query.all()
    return render_template(
        'contract_edit.html',
        contract=contract,
        doc=doc,
        orgs=orgs,
        categories=CATEGORIES,
        user=current_user,
    )


@bp.route('/addendum', methods=['GET', 'POST'])
@login_required
def addendum_start_page():
    """Выбрать договор для доп. соглашения."""
    if request.method == 'POST':
        cid = request.form.get('contract')
        if cid:
            return redirect(url_for('docflow.contract_addendum_create', contract_id=cid))
    contracts = Contract.query.order_by(Contract.id.desc()).all()
    return render_template('addendum_start.html', contracts=contracts)


@bp.route('/termination', methods=['GET', 'POST'])
@login_required
def termination_start_page():
    """Выбрать договор для расторжения."""
    if request.method == 'POST':
        cid = request.form.get('contract')
        if cid:
            return redirect(url_for('docflow.contract_termination_create', contract_id=cid))
    contracts = Contract.query.order_by(Contract.id.desc()).all()
    return render_template('termination_start.html', contracts=contracts)


@bp.route('/contracts/<int:contract_id>/addendum/new', methods=['GET', 'POST'])
@role_required('editor', 'admin')
def contract_addendum_create(contract_id):
    """Создать дополнительное соглашение."""
    contract = Contract.query.get(contract_id)
    if not contract:
        abort(404)
    if request.method == 'POST':
        number = request.form.get('number')
        signed_date = request.form.get('signed_date')
        comment = request.form.get('comment')
        file = request.files.get('file')
        filename = None
        if file and file.filename:
            if not allowed_file(file.filename):
                flash('Недопустимый тип файла', 'danger')
                return redirect(request.referrer or url_for('docflow.contract_detail_page', contract_id=contract_id))
            filename = save_uploaded(file, f"{contract.document_id}_add", contract.company_id)
        addendum = Addendum(
            contract_id=contract_id,
            number=number,
            signed_date=signed_date,
            comment=comment,
            file_name=filename,
        )
        db.session.add(addendum)
        record_event(contract.document_id, current_user.id, 'create addendum')
        db.session.commit()
        notify('Добавлено соглашение', f'К договору {contract.document_id} добавлено доп. соглашение')
        return redirect(url_for('docflow.contract_detail_page', contract_id=contract_id))
    return render_template('contract_addendum.html', contract=contract)


@bp.route('/contracts/<int:contract_id>/terminate/new', methods=['GET', 'POST'])
@role_required('editor', 'admin')
def contract_termination_create(contract_id):
    """Создать запись о расторжении договора."""
    contract = Contract.query.get(contract_id)
    if not contract:
        abort(404)
    if request.method == 'POST':
        date = request.form.get('date')
        reason = request.form.get('reason')
        file = request.files.get('file')
        filename = None
        if file and file.filename:
            if not allowed_file(file.filename):
                flash('Недопустимый тип файла', 'danger')
                return redirect(request.referrer or url_for('docflow.contract_detail_page', contract_id=contract_id))
            filename = save_uploaded(file, f"{contract.document_id}_term", contract.company_id)
        term = Termination(
            contract_id=contract_id,
            date=date,
            reason=reason,
            file_name=filename,
        )
        db.session.add(term)
        record_event(contract.document_id, current_user.id, 'terminate contract')
        db.session.commit()
        notify('Расторжение договора', f'Договор {contract.document_id} расторгнут')
        return redirect(url_for('docflow.contract_detail_page', contract_id=contract_id))
    return render_template('contract_termination.html', contract=contract)


@bp.route('/contracts/<int:contract_id>/delete', methods=['POST'])
@role_required('editor', 'admin')
def contract_delete_page(contract_id):
    contract = Contract.query.get(contract_id)
    if contract:
        doc = Document.query.get(contract.document_id)
        reason = request.form.get('reason') if current_user.role == 'admin' else None
        record_event(contract.document_id, current_user.id, 'delete contract', reason)
        if doc:
            if doc.file_name:
                remove_file(doc.file_name)
            db.session.delete(doc)
        db.session.delete(contract)
        db.session.commit()
        notify('Удалён договор', f'Договор {contract_id} удалён')
    return redirect(url_for('docflow.contracts_page'))


# Глобальные обработчики ошибок
@bp.app_errorhandler(403)
def handle_403(error):
    flash('Недостаточно прав для выполнения операции', 'warning')
    return redirect(request.referrer or url_for('docflow.index'))


@bp.app_errorhandler(404)
def handle_404(error):
    flash('Страница не найдена', 'danger')
    return redirect(request.referrer or url_for('docflow.index'))


@bp.app_errorhandler(500)
def handle_500(error):
    flash('Внутренняя ошибка сервера', 'danger')
    return redirect(request.referrer or url_for('docflow.index'))
