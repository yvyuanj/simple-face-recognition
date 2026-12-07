"""
数据模型定义：
- Person：底库人员（已登记、可被识别的人），每人一张登记照片。
- Record：一次识别记录（抓拍照片、比对结果、相似度、时间）。
"""
from django.db import models


class Person(models.Model):
    """底库人员表：在“人脸登记”页面录入，作为后台比对的参照。"""

    name = models.CharField("姓名", max_length=50)
    # 工号/学号，便于业务上唯一标识一个人，允许为空
    employee_id = models.CharField("工号/学号", max_length=30, blank=True)
    # 登记照片：上传后保存到 media/faces 目录
    photo = models.ImageField("登记照片", upload_to="faces/")
    created_at = models.DateTimeField("登记时间", auto_now_add=True)
    # 后期修改时间，用于人员信息编辑留痕
    updated_at = models.DateTimeField("修改时间", auto_now=True)

    class Meta:
        verbose_name = "底库人员"
        verbose_name_plural = "底库人员"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name}({self.employee_id or '无编号'})"


class Record(models.Model):
    """识别记录表：每抓拍比对一次就写入一条，命中则关联到对应 Person。"""

    # 命中的人员；未识别出来时允许为空（null）
    person = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="命中人员",
    )
    # 本次抓拍的照片，保存到 media/captures 目录
    capture = models.ImageField("抓拍照片", upload_to="captures/")
    # 与底库最相似照片的相似度（0~1），未识别时也记录最高分
    similarity = models.FloatField("相似度", default=0.0)
    # 识别结果：success=识别成功，unknown=未识别
    result = models.CharField(
        "识别结果",
        max_length=10,
        choices=[("success", "识别成功"), ("unknown", "未识别")],
        default="unknown",
    )
    note = models.CharField("备注", max_length=100, blank=True)
    created_at = models.DateTimeField("识别时间", auto_now_add=True)

    class Meta:
        verbose_name = "识别记录"
        verbose_name_plural = "识别记录"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_result_display()} - {self.created_at:%Y-%m-%d %H:%M}"


class EnrollBatch(models.Model):
    """一次入库任务：上传或拍摄的一张合影，系统从中检出若干张人脸。"""

    # 原始上传图/拍摄图，留档便于追溯
    source_image = models.ImageField("原始照片", upload_to="enroll_batches/")
    # 本次检出的总人数
    face_count = models.IntegerField("检出人数", default=0)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "入库批次"
        verbose_name_plural = "入库批次"
        ordering = ["-created_at"]

    def __str__(self):
        return f"批次{batch_label(self.id)}（{self.face_count}人）"


class PendingFace(models.Model):
    """
    批次中的某一张人脸（编号 index_no，从 1 开始，按人脸从左到右排序）。
    逐个进入编辑页填写信息；比中库里已有的人则标记为“人物已存在”。
    """

    # 状态：pending=待编辑，saved=已入库，exists=库中已存在，skip=手动跳过
    STATUS_CHOICES = [
        ("pending", "待编辑"),
        ("saved", "已入库"),
        ("exists", "人物已存在"),
        ("skip", "已跳过"),
    ]

    batch = models.ForeignKey(
        EnrollBatch, on_delete=models.CASCADE, related_name="faces", verbose_name="所属批次"
    )
    # 编号：本次批次内的第几张人脸（1、2、3……）
    index_no = models.IntegerField("编号")
    # 从原始照片中裁剪出来的人脸小图
    crop = models.ImageField("人脸裁剪图", upload_to="pending/")
    # 检测时与底库比对命中的人员（没有则为空）
    matched_person = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="比对命中人员",
    )
    matched_score = models.FloatField("比对相似度", default=0.0)
    status = models.CharField("状态", max_length=10, choices=STATUS_CHOICES, default="pending")
    # 命中原因备注，例如“信息重复”（姓名+工号已存在）
    note = models.CharField("备注", max_length=50, blank=True)
    # 入库后关联的人员
    person = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="对应人员",
    )

    class Meta:
        verbose_name = "待处理人脸"
        verbose_name_plural = "待处理人脸"
        ordering = ["batch_id", "index_no"]
        # 同批次内编号唯一
        unique_together = ("batch", "index_no")

    def __str__(self):
        return f"批次{batch_label(self.batch_id)} 第{self.index_no}人"


def batch_label(batch_id):
    """把批次 id 显示成 #1、#2 这样的短编号，方便页面使用。"""
    return f"#{batch_id}"
