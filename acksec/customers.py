from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


class EmailAlreadyRegistered(Exception):
    pass


def create_customer(conn, *, email, password_hash, first_name, last_name, birth_date,
                    street, zip_code, city, phone):
    try:
        return conn.execute(text("""
            INSERT INTO customer
                (email, password_hash, first_name, last_name, birth_date, street, zip, city, phone)
            VALUES
                (:email, :password_hash, :first_name, :last_name, :birth_date, :street, :zip, :city, :phone)
        """), {"email": email, "password_hash": password_hash, "first_name": first_name,
               "last_name": last_name, "birth_date": birth_date, "street": street,
               "zip": zip_code, "city": city, "phone": phone}).lastrowid
    except IntegrityError as error:
        if "uq_customer_email" in str(error.orig):
            raise EmailAlreadyRegistered() from None
        raise


def enable_totp(conn, customer_id, encrypted_secret, step):
    result = conn.execute(text("""
        UPDATE customer SET totp_secret = :secret, totp_last_step = :step
        WHERE id = :id AND totp_secret IS NULL
    """), {"secret": encrypted_secret, "step": step, "id": customer_id})
    return result.rowcount == 1
