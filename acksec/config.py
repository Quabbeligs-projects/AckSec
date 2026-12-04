import os
import secrets
from datetime import timedelta
p
EXAMPLE_SECRET = "change-me"
MIN_SECRET_LENGTH = 32


def _secret_key_from_env():
    key = os.environ.get("SECRET_KEY", "").strip()
    if not key:
        raise RuntimeError("SECRET_KEY is not set, see .env.example")
    if key.startswith(EXAMPLE_SECRET):
        raise RuntimeError("SECRET_KEY is still the example value, generate a real one")
    if len(key) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters")
    return key


def _database_url_from_env():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not set, docker-compose.yml builds it from MYSQL_APP_PASSWORD")
    return url


def _totp_key_from_env(secret_key):
    key = os.environ.get("TOTP_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError("TOTP_ENCRYPTION_KEY is not set, see .env.example")
    try:
        raw = bytes.fromhex(key)
    except ValueError:
        raw = b""
    if len(raw) != 32:
        raise RuntimeError("TOTP_ENCRYPTION_KEY must be 64 hex characters (openssl rand -hex 32)")
    if key == secret_key:
        raise RuntimeError("TOTP_ENCRYPTION_KEY must be different from SECRET_KEY")
    return raw


class Config:
    DEBUG = False
    TESTING = False
    LOG_LEVEL = "INFO"

    SESSION_COOKIE_NAME = "__Host-acksec_session"
    SESSION_COOKIE_SECURE = True
    SESSION_IDLE_TIMEOUT = timedelta(minutes=10)
    SESSION_ABSOLUTE_TIMEOUT = timedelta(hours=2)

    WTF_CSRF_TIME_LIMIT = int(SESSION_ABSOLUTE_TIMEOUT.total_seconds())
    MAX_CONTENT_LENGTH = 64 * 1024

    def __init__(self):
        self.SECRET_KEY = _secret_key_from_env()
        self.DATABASE_URL = _database_url_from_env()
        self.TOTP_ENCRYPTION_KEY = _totp_key_from_env(self.SECRET_KEY)


class DevelopmentConfig(Config):
    DEBUG = True
    LOG_LEVEL = "DEBUG"
    SESSION_COOKIE_NAME = "acksec_session"
    SESSION_COOKIE_SECURE = False


class TestingConfig(Config):
    TESTING = True

    def __init__(self):
        self.SECRET_KEY = secrets.token_hex(32)
        self.TOTP_ENCRYPTION_KEY = secrets.token_bytes(32)
        self.DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip() or None

class ProductionConfig(Config):
    pass

CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}

def load_config(env_name):
    try:
        config_class = CONFIGS[env_name]
    except KeyError:
        raise RuntimeError(
            f"unknown ACKSEC_ENV '{env_name}', use one of: {', '.join(CONFIGS)}"
        ) from None
    return config_class()
