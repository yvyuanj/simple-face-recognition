"""
ASGI 入口：支持异步部署时使用。
"""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "face_system.settings")

application = get_asgi_application()
