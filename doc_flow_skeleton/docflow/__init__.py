import os
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_mail import Mail
from dotenv import load_dotenv

# Создаём объекты расширений
db = SQLAlchemy()
login_manager = LoginManager()
mail = Mail()


def create_app():
    """Фабрика приложения."""
    load_dotenv()
    template_dir = os.path.join(os.path.dirname(__file__), "..", "templates")
    app = Flask(__name__, template_folder=template_dir)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "change-me")
    db_path = os.getenv(
        "DB_PATH",
        os.path.join(os.path.dirname(__file__), "..", "documents.db"),
    )
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_path}"

    # Настройки почты
    app.config["MAIL_SERVER"] = os.getenv("MAIL_SERVER", "localhost")
    app.config["MAIL_PORT"] = int(os.getenv("MAIL_PORT", "25"))
    app.config["MAIL_USERNAME"] = os.getenv("MAIL_USERNAME")
    app.config["MAIL_PASSWORD"] = os.getenv("MAIL_PASSWORD")
    app.config["MAIL_USE_TLS"] = os.getenv("MAIL_USE_TLS", "false").lower() == "true"
    app.config["MAIL_USE_SSL"] = os.getenv("MAIL_USE_SSL", "false").lower() == "true"
    app.config["ADMIN_EMAIL"] = os.getenv("ADMIN_EMAIL")

    db.init_app(app)
    login_manager.init_app(app)
    mail.init_app(app)

    from . import models, routes

    with app.app_context():
        db.create_all()
        app.register_blueprint(routes.bp)
    return app
