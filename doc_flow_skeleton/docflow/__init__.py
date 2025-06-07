import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_mail import Mail
from flask_wtf import CSRFProtect
from flask_wtf.csrf import generate_csrf
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv

# Создаём объекты расширений
db = SQLAlchemy()
login_manager = LoginManager()
mail = Mail()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")


def create_app():
    """Фабрика приложения."""
    load_dotenv()
    template_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "templates")
    )
    static_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "static"))
    app = Flask(__name__, template_folder=template_dir, static_folder=static_dir)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-me")
    app.config["SITE_NAME"] = os.getenv("SITE_NAME", "Документооборот")
    app.config["BOOTSWATCH_THEME"] = os.getenv("BOOTSWATCH_THEME", "flatly")

    # Настройки безопасности cookie
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    )
    db_path = os.getenv(
        "DB_PATH",
        os.path.join(os.path.dirname(__file__), "..", "documents.db"),
    )
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"
    # Отключаем лишние сигналы SQLAlchemy для экономии ресурсов
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Настройки почты
    app.config["MAIL_SERVER"] = os.getenv("MAIL_SERVER")
    app.config["MAIL_PORT"] = int(os.getenv("MAIL_PORT", "25"))
    app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
    app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")
    app.config["MAIL_USE_TLS"] = os.getenv("MAIL_USE_TLS", "false").lower() == "true"
    app.config["MAIL_USE_SSL"] = os.getenv("MAIL_USE_SSL", "false").lower() == "true"
    app.config["ADMIN_EMAIL"] = os.getenv("ADMIN_EMAIL")

    app.config["UPLOAD_FOLDER"] = os.getenv(
        "UPLOAD_FOLDER",
        os.path.join(os.path.dirname(__file__), "..", "uploads"),
    )
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    # Настройки reCAPTCHA
    app.config["RECAPTCHA_PUBLIC_KEY"] = os.getenv("RECAPTCHA_PUBLIC_KEY")
    app.config["RECAPTCHA_PRIVATE_KEY"] = os.getenv("RECAPTCHA_PRIVATE_KEY")
    app.config["RATE_LIMIT_LOGIN"] = os.getenv("RATE_LIMIT_LOGIN", "5/minute")

    csrf.init_app(app)
    limiter.init_app(app)
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "docflow.login"
    login_manager.login_message = "Пожалуйста, войдите для доступа к странице"
    mail.init_app(app)

    @app.template_filter('format_steps')
    def format_steps_filter(raw: str) -> str:
        """Красиво отобразить шаги маршрута."""
        from .routes import parse_steps

        parts = []
        for role, text in parse_steps(raw or ''):
            parts.append(f"{role + ': ' if role else ''}{text}")
        return '; '.join(parts)

    @app.template_filter('department_label')
    def department_label_filter(value: str) -> str:
        from .routes import department_label

        return department_label(value)

    @app.context_processor
    def inject_csrf_token():
        """Передаём функцию генерации CSRF-токена в шаблоны."""
        return dict(csrf_token=generate_csrf)

    @app.context_processor
    def inject_user():
        """Добавляем текущего пользователя в шаблоны."""
        from flask_login import current_user

        user = current_user if current_user.is_authenticated else None
        return dict(user=user)

    @app.context_processor
    def inject_settings():
        """Передаём название сайта и тему в шаблоны."""
        return dict(site_name=app.config.get("SITE_NAME"), theme=app.config.get("BOOTSWATCH_THEME"))

    from . import models, routes

    with app.app_context():
        db.create_all()
        # Создаём администратора по умолчанию, если его нет
        admin_user = os.getenv("ADMIN_USERNAME", "admin")
        admin_pass = os.getenv("ADMIN_PASSWORD", "admin")
        if not models.User.query.filter_by(username=admin_user).first():
            user = models.User(username=admin_user, role="admin")
            user.set_password(admin_pass)
            db.session.add(user)
            db.session.commit()

        settings = models.SmtpSettings.query.first()
        if not settings:
            settings = models.SmtpSettings(
                server=app.config["MAIL_SERVER"],
                port=app.config["MAIL_PORT"],
                username=app.config.get("MAIL_USERNAME"),
                password=app.config.get("MAIL_PASSWORD"),
                use_tls=app.config.get("MAIL_USE_TLS"),
                use_ssl=app.config.get("MAIL_USE_SSL"),
                admin_email=app.config.get("ADMIN_EMAIL"),
            )
            db.session.add(settings)
            db.session.commit()
        else:
            app.config.update(
                MAIL_SERVER=settings.server,
                MAIL_PORT=settings.port,
                MAIL_USERNAME=settings.username,
                MAIL_PASSWORD=settings.password,
                MAIL_USE_TLS=settings.use_tls,
                MAIL_USE_SSL=settings.use_ssl,
                ADMIN_EMAIL=settings.admin_email,
            )

        general = models.AppSettings.query.first()
        if not general:
            general = models.AppSettings(
                rate_limit_login=app.config["RATE_LIMIT_LOGIN"],
                recaptcha_public_key=app.config.get("RECAPTCHA_PUBLIC_KEY"),
                recaptcha_private_key=app.config.get("RECAPTCHA_PRIVATE_KEY"),
            )
            db.session.add(general)
            db.session.commit()
        else:
            app.config.update(
                RATE_LIMIT_LOGIN=general.rate_limit_login or app.config["RATE_LIMIT_LOGIN"],
                RECAPTCHA_PUBLIC_KEY=general.recaptcha_public_key,
                RECAPTCHA_PRIVATE_KEY=general.recaptcha_private_key,
            )

        app.register_blueprint(routes.bp)
    return app
