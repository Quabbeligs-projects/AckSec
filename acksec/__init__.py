import os

from dotenv import load_dotenv
from flask import Flask

from acksec.config import load_config


def create_app(env_name=None):
    app = Flask(__name__)

    load_dotenv()
    env_name = env_name or os.environ.get("ACKSEC_ENV", "production")
    app.config.from_object(load_config(env_name))

    from acksec.logging_setup import configure_logging, register_request_id
    configure_logging(app.config["LOG_LEVEL"])
    register_request_id(app)

    from acksec.db import init_db
    init_db(app)

    from acksec.sessions import init_sessions
    init_sessions(app)

    from acksec.csrf import init_csrf
    init_csrf(app)

    from acksec.errors import register_error_handlers
    register_error_handlers(app)

    from acksec.health import bp as health_bp
    app.register_blueprint(health_bp)

    from acksec.public import bp as public_bp
    app.register_blueprint(public_bp)

    from acksec.registration import bp as registration_bp
    app.register_blueprint(registration_bp)

    from acksec.two_factor import bp as two_factor_bp
    app.register_blueprint(two_factor_bp)

    return app
