"""在 Django 后台注册模型，便于直接查看人员与识别记录。"""
from django.contrib import admin

from .models import Person, Record


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("name", "employee_id", "created_at")
    search_fields = ("name", "employee_id")


@admin.register(Record)
class RecordAdmin(admin.ModelAdmin):
    list_display = ("result", "person", "similarity", "created_at")
    list_filter = ("result",)
