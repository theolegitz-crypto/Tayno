import os
from datetime import timedelta


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///max.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_TIME_LIMIT = None

    MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "noreply@tayno.local")

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "app/static/uploads")
    MUSIC_PROVIDER = os.getenv("MUSIC_PROVIDER", "applemusic")
    MUSIC_LOCAL_FALLBACK = os.getenv("MUSIC_LOCAL_FALLBACK", "true").lower() == "true"
    MUSIC_CACHE_TTL_SECONDS = int(os.getenv("MUSIC_CACHE_TTL_SECONDS", "180"))
    APPLE_MUSIC_DEVELOPER_TOKEN = os.getenv("APPLE_MUSIC_DEVELOPER_TOKEN", "")
    APPLE_MUSIC_STOREFRONT = os.getenv("APPLE_MUSIC_STOREFRONT", "us")
    APPLE_MUSIC_APP_NAME = os.getenv("APPLE_MUSIC_APP_NAME", "Tayno")
    APPLE_MUSIC_APP_BUILD = os.getenv("APPLE_MUSIC_APP_BUILD", "1.0")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

