#!/usr/bin/env python
# Django 命令行入口：负责启动开发服务器、数据库迁移等命令
import os
import sys


def main():
    # 指定 Django 项目配置模块位置（face_system.settings）
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "face_system.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "无法导入 Django，请先执行 pip install -r requirements.txt"
        ) from exc
    # 把命令行参数交给 Django 处理，例如 runserver / makemigrations / migrate
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
