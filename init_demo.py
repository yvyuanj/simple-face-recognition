"""
初始化演示账号：创建一个默认管理员（用户名 admin，密码 123456）。
已存在则跳过。使用方式：python init_demo.py
"""
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "face_system.settings")
django.setup()

from django.contrib.auth.models import User

USERNAME = "admin"
PASSWORD = "123456"

if not User.objects.filter(username=USERNAME).exists():
    User.objects.create_superuser(USERNAME, "", PASSWORD)
    print(f"已创建演示账号：用户名 {USERNAME}，密码 {PASSWORD}")
else:
    print(f"账号 {USERNAME} 已存在，跳过创建")
