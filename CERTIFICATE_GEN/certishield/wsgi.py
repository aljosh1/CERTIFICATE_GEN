"""WSGI entry point for production servers (waitress, gunicorn, etc.)."""

from app import create_app
from app.config import Config

application = create_app(Config())
app = application
