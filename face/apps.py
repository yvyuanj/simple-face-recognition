"""
face 应用配置：注册本应用的名称标识。
"""
from django.apps import AppConfig


class FaceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "face"
    verbose_name = "人脸识别系统"
