"""
Django 项目全局配置（简易人脸识别系统）
一个 Django 进程，包含：登录、人脸识别、结果、记录、人脸登记 五个页面。
"""
from pathlib import Path

# BASE_DIR 指向项目根目录（manage.py 所在目录）
BASE_DIR = Path(__file__).resolve().parent.parent

# 开发演示用密钥；生产环境应通过环境变量注入并更换
SECRET_KEY = "demo-secret-key-change-in-production"

# 调试模式：演示阶段开启，便于看到报错详情
DEBUG = True

# 允许访问的主机名；演示环境放开本地访问
ALLOWED_HOSTS = ["*"]

# 已安装的应用：django 自带能力 + 本项目的 face 应用
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "face",
]

# 请求处理中间件：会话、登录权限、消息提示等
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# 根路由配置文件
ROOT_URLCONF = "face_system.urls"

# 模板配置：从各应用的 templates 目录下加载 HTML
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# WSGI 应用入口（部署时使用）
WSGI_APPLICATION = "face_system.wsgi.application"

# 数据库：演示使用 SQLite，文件落在项目根目录 db.sqlite3
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# 密码校验（演示阶段使用默认规则）
AUTH_PASSWORD_VALIDATORS = []

# 国际化：中文、上海时区
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

# 静态文件（CSS/JS 等）访问前缀与收集目录
STATIC_URL = "static/"

# 媒体文件：底库人脸照、抓拍照片的存放目录与访问 URL
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "/media/"

# 默认主键字段类型
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# 未登录时访问受保护页面，自动跳转到登录页
LOGIN_URL = "/login/"
# 登录成功后的默认跳转地址
LOGIN_REDIRECT_URL = "/"
