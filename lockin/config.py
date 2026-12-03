"""Application configuration. Everything sensitive comes from environment variables."""
import os
import secrets


class Config:
    # The app is stateless (no sessions or cookies), but Flask expects a key.
    # Set SECRET_KEY in Azure "Environment variables"; a random fallback is used otherwise.
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    # Reject request bodies larger than 100 KB by default.
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_CONTENT_LENGTH", 100 * 1024))
    JSON_AS_ASCII = False
