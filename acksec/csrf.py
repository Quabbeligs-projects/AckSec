import logging

from flask_wtf.csrf import CSRFError, CSRFProtect

from acksec.errors import render_error

log = logging.getLogger(__name__)

csrf = CSRFProtect()


def init_csrf(app):
    csrf.init_app(app)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        log.warning("csrf check failed: %s", error.description)
        return render_error(
            400,
            title="Formular ungültig",
            text="Das Formular ist abgelaufen oder ungültig. Bitte laden Sie die Seite neu und versuchen Sie es nochmals.",
        )
