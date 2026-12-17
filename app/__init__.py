from flask import Flask, render_template, request
from dotenv import load_dotenv
from werkzeug.exceptions import HTTPException
from .config import Config
from .extensions import csrf, db, login_manager, migrate


def create_app(config_object=Config):
    load_dotenv()
    app = Flask(__name__)
    app.config.from_object(config_object)
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    app.jinja_env.filters["from_json"] = lambda value: __import__('json').loads(value or "[]")

    login_manager.init_app(app)

    from . import models  # noqa: F401
    from .routes.auth import bp as auth_bp
    from .routes.main import bp as main_bp
    from .routes.admin import bp as admin_bp
    from .routes.production import bp as production_bp
    from .routes.quality import bp as quality_bp
    from .routes.reports import bp as reports_bp
    from .routes.traceability import bp as traceability_bp
    from .routes.cli import register_cli
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(production_bp)
    app.register_blueprint(quality_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(traceability_bp)
    register_cli(app)

    @app.errorhandler(403)
    def forbidden(_):
        return render_template("error.html", code=403, message="You do not have permission to access this resource."), 403

    @app.errorhandler(404)
    def missing(_):
        return render_template("error.html", code=404, message="The requested page was not found."), 404

    @app.errorhandler(Exception)
    def unhandled_error(error):
        if isinstance(error, HTTPException):
            return error
        app.logger.exception("Unhandled request error: %s %s", request.method, request.path)
        return render_template("error.html", code=500, message="An unexpected application error occurred. Check the server log for the diagnostic traceback."), 500

    return app
