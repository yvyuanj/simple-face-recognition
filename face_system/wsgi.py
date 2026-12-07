"""
WSGI 入口：生产部署时由 Web 服务器（如 uWSGI/Gunicorn）调用本模块。
"""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "face_system.settings")

application = get_wsgi_application()
