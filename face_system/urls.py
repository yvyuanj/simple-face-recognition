"""
项目根路由：把 /media/ 媒体文件和 face 应用的路由挂载进来。
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    # Django 自带后台（可用于直接查看人员与记录数据）
    path("admin/", admin.site.urls),
    # 人脸系统的全部页面与接口，统一由 face 应用的 urls.py 定义
    path("", include("face.urls")),
]

# 开发阶段：让 Django 直接对外提供 media 目录下的照片访问
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
