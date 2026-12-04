from flask import g, render_template
from werkzeug.exceptions import HTTPException, InternalServerError

from acksec.logging_setup import new_request_id

MESSAGES = {
    400: ("Ungültige Anfrage", "Die Anfrage konnte nicht verarbeitet werden. Bitte versuchen Sie es nochmals."),
    403: ("Kein Zugriff", "Sie haben keine Berechtigung für diese Seite."),
    404: ("Seite nicht gefunden", "Diese Seite gibt es nicht."),
    405: ("Nicht erlaubt", "Diese Aktion ist hier nicht möglich."),
    413: ("Anfrage zu gross", "Die gesendeten Daten sind zu gross."),
    429: ("Zu viele Anfragen", "Sie haben zu viele Anfragen gesendet. Bitte warten Sie einen Moment."),
    500: ("Interner Fehler", "Bei uns ist etwas schiefgelaufen. Der Fehler wurde protokolliert."),
}
FALLBACK = ("Fehler", "Die Anfrage konnte nicht verarbeitet werden.")

def render_error(status, title=None, text=None, reference=None):
    default_title, default_text = MESSAGES.get(status, FALLBACK)
    return render_template(
        "error.html", status=status, title=title or default_title,
        text=text or default_text, reference=reference,
    ), status


def register_error_handlers(app):
    @app.errorhandler(HTTPException)
    def handle_http_error(error):
        if isinstance(error, InternalServerError):
            return handle_unexpected_error(error.original_exception or error)
        return render_error(error.code)

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        reference = g.get("request_id") or new_request_id()
        app.logger.exception("unhandled error", exc_info=error)
        return render_error(500, reference=reference)
