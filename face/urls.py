"""face 应用路由：把每个页面/接口映射到对应视图。"""
from django.urls import path

from . import views

urlpatterns = [
    path("login/", views.login_view, name="login"),          # 登录页
    path("logout/", views.logout_view, name="logout"),       # 退出
    path("", views.index_view, name="index"),                 # 人脸识别页
    path("capture/", views.capture_view, name="capture"),    # 抓拍提交（比对+写记录）
    path("result/<int:record_id>/", views.result_view, name="result"),  # 结果页
    path("records/", views.records_view, name="records"),     # 记录页

    # 人脸入库：上传/拍照 → 检测编号 → 逐个编辑 → 完成
    path("enroll/", views.enroll_view, name="enroll"),
    path("enroll/detect/", views.enroll_detect, name="enroll_detect"),
    path("enroll/batch/<int:batch_id>/<int:no>/", views.enroll_step, name="enroll_step"),
    path("enroll/batch/<int:batch_id>/done/", views.enroll_done, name="enroll_done"),

    # 人员管理：列表、修改、删除
    path("people/", views.people_view, name="people"),
    path("people/<int:pk>/edit/", views.person_edit, name="person_edit"),
    path("people/<int:pk>/delete/", views.person_delete, name="person_delete"),
]