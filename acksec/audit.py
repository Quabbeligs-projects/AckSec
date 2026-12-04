import json

from flask import has_request_context, request
from sqlalchemy import text


def log_event(conn, action, actor_type, *, actor_customer_id=None, actor_employee_id=None,
              subject_customer_id=None, subject_account_id=None, reason=None, details=None):
    ip_address = request.remote_addr if has_request_context() else None
    conn.execute(text("""
        INSERT INTO audit_log
            (actor_type, actor_customer_id, actor_employee_id, action,
             subject_customer_id, subject_account_id, reason, ip_address, details)
        VALUES
            (:actor_type, :actor_customer_id, :actor_employee_id, :action,
             :subject_customer_id, :subject_account_id, :reason, :ip_address, :details)
    """), {
        "actor_type": actor_type,
        "actor_customer_id": actor_customer_id,
        "actor_employee_id": actor_employee_id,
        "action": action,
        "subject_customer_id": subject_customer_id,
        "subject_account_id": subject_account_id,
        "reason": reason,
        "ip_address": ip_address,
        "details": json.dumps(details) if details is not None else None,
    })
