"""
视图（页面与接口）。

一、识别主线：
    登录 → 人脸识别页(打开摄像头/抓拍) → 后台比对 → 显示结果 → 写入记录

二、人脸入库主线（本轮新增）：
    上传照片或拍照 → 检测照片中人物个数 → 按从左到右编号 1..N
    → 逐个编号与库中已有人员比对 → 未命中则填写信息入库
    → 命中则提示“人物已存在”，可跳过或强制新建
    → 人员信息支持后期修改、删除
"""
import base64
import datetime
import os

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .models import EnrollBatch, PendingFace, Person, Record
from .service import (
    SIMILARITY_THRESHOLD,
    best_match,
    compare_with_database,
    crop_face,
    detect_faces,
    prepare_upload_image,
)


# ---------- 1. 登录 ----------
def login_view(request):
    """登录页：GET 展示表单，POST 校验账号密码并登录。"""
    error = ""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        # Django 自带账号校验：成功返回用户对象，失败返回 None
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)  # 写入会话，标记已登录
            return redirect("index")
        error = "用户名或密码错误"
    return render(request, "face/login.html", {"error": error})


def logout_view(request):
    """退出登录，回到登录页。"""
    logout(request)
    return redirect("login")


# ---------- 2. 人脸识别页（打开摄像头 + 抓拍） ----------
@login_required
def index_view(request):
    """人脸识别主页：页面内用浏览器调用摄像头，抓拍后提交到 /capture/。"""
    context = {
        "person_count": Person.objects.count(),  # 底库人数，供页面提示
        "threshold": SIMILARITY_THRESHOLD,
    }
    return render(request, "face/index.html", context)


# ---------- 抓拍提交：后台比对 + 写入记录 ----------
@login_required
def capture_view(request):
    """
    接收前端抓拍的 base64 图片：
    落盘保存 → 与底库比对 → 写入 Record → 跳转到结果页。
    """
    if request.method != "POST":
        return redirect("index")

    data_url = request.POST.get("image", "")
    image_bytes = _decode_data_url(data_url)
    if not image_bytes:
        return redirect("index")

    # 用时间戳生成不重复的文件名
    timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    capture_name = f"capture_{timestamp}.jpg"

    # 落盘前统一转灰度并压缩，减小存储占用（识别同链路，仍用压缩后的图比对）
    stored_bytes = prepare_upload_image(image_bytes)

    # 先创建记录并把抓拍图落盘，再做比对
    record = Record(capture=ContentFile(stored_bytes, name=capture_name))
    record.save()

    result = compare_with_database(record.capture.path)

    record.person = result["best_person"]
    record.similarity = result["best_score"]
    record.result = result["result"]
    record.save()

    return redirect("result", record_id=record.id)


# ---------- 3. 结果页 ----------
@login_required
def result_view(request, record_id):
    """展示某次识别的结果：命中人员、相似度、抓拍图及底库对比列表。"""
    record = get_object_or_404(Record, id=record_id)
    comparison = compare_with_database(record.capture.path)
    context = {
        "record": record,
        "matches": comparison["matches"],
        "threshold": SIMILARITY_THRESHOLD,
    }
    return render(request, "face/result.html", context)


# ---------- 4. 识别记录页 ----------
@login_required
def records_view(request):
    """历史识别记录列表，按时间倒序展示。"""
    records = Record.objects.all().select_related("person")
    return render(request, "face/records.html", {"records": records})


# ==================================================================
# 五、人脸入库主线（新流程）
# ==================================================================
@login_required
def enroll_view(request):
    """
    入库首页：上传照片或调用摄像头拍摄，提交后进入检测。
    下方列出最近几批入库任务，方便回看。
    """
    batches = EnrollBatch.objects.all()[:5]
    return render(
        request,
        "face/enroll.html",
        {"batches": batches, "person_count": Person.objects.count(), "error": ""},
    )


@login_required
def enroll_detect(request):
    """
    第 1 步：接收上传/拍摄的照片，检测人数并建立批次。

    这里一次性做完“检测 + 编号 + 比对”，把 N 张人脸都存成 PendingFace，
    后面的编辑页只是逐个走一遍，避免用户中途刷新丢失检测结果。
    """
    if request.method != "POST":
        return redirect("enroll")

    # 两种来源：文件上传 photo，或摄像头拍照 image(base64)
    image_bytes = None
    upload = request.FILES.get("photo")
    if upload:
        image_bytes = upload.read()
    else:
        image_bytes = _decode_data_url(request.POST.get("image", ""))

    if not image_bytes:
        return _enroll_error(request, "没有收到照片，请重新上传或拍摄")

    # 1) 检测照片中的所有人脸（已按从左到右排序）
    boxes, image = detect_faces(image_bytes)
    if not boxes:
        return _enroll_error(request, "未检测到人脸，请换一张清晰、正面、无遮挡的照片")

    # 2) 建立批次，留档原始照片（落盘前转灰度 + 限长边，比原彩色图小 80% 以上）
    stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    batch = EnrollBatch.objects.create(
        source_image=ContentFile(
            prepare_upload_image(image_bytes), name=f"batch_{stamp}.jpg"
        ),
        face_count=len(boxes),
    )

    # 3) 逐张裁剪 + 与底库比对，生成编号 1..N
    for index, box in enumerate(boxes, start=1):
        crop_bytes = crop_face(image, box)
        if not crop_bytes:
            continue
        # 与底库比对一次：person 命中才非空，score 为相似度
        match = best_match(crop_bytes)
        person = match["person"]
        score = match["score"]
        exists = match["is_match"]
        PendingFace.objects.create(
            batch=batch,
            index_no=index,
            crop=ContentFile(crop_bytes, name=f"b{batch.id}_{index}.jpg"),
            matched_person=person if exists else None,
            matched_score=score,
            status="exists" if exists else "pending",
        )

    # 4) 从第 1 号开始逐个编辑
    return redirect("enroll_step", batch_id=batch.id, no=1)


@login_required
def enroll_step(request, batch_id, no):
    """
    第 2 步：编辑第 no 号人脸的信息。

    GET  ：展示编号、裁剪图、比对结果（是否已存在）和填写表单
    POST ：action=save 保存入库（或对已存在的人强制新建）
           action=skip 跳过此编号
    完成后自动跳到下一个编号；没有下一个则进入完成页。
    """
    batch = get_object_or_404(EnrollBatch, id=batch_id)
    face = get_object_or_404(PendingFace, batch=batch, index_no=no)

    if request.method == "POST":
        action = request.POST.get("action", "save")

        if action in ("save", "force_save"):
            name = request.POST.get("name", "").strip()
            employee_id = request.POST.get("employee_id", "").strip()
            if not name:
                # 姓名为空时留在当前页并提示
                return render(
                    request,
                    "face/enroll_step.html",
                    _step_context(batch, face, error="请填写姓名"),
                )

            # 第二道查重：姓名 + 工号完全相同的记录已存在，直接拦下
            # （force_save 表示用户确认“确实是另一个同名人”，跳过这一道）
            if action == "save" and employee_id:
                duplicate = Person.objects.filter(
                    name=name, employee_id=employee_id
                ).first()
                if duplicate:
                    face.matched_person = duplicate
                    face.status = "exists"
                    face.note = "信息重复"
                    face.save()
                    return render(
                        request,
                        "face/enroll_step.html",
                        _step_context(
                            batch,
                            face,
                            error="人物已存在：库中已有同名同工号的记录，已跳过创建。"
                                  "若确实是另一个人，请点“仍然新建”。",
                        ),
                    )

            # 用裁剪好的人脸小图作为登记照入库
            person = Person.objects.create(name=name, employee_id=employee_id)
            face.crop.open("rb")
            person.photo.save(f"p{person.id or 'new'}.jpg", ContentFile(face.crop.read()), save=True)
            face.crop.close()

            face.person = person
            face.status = "saved"
            face.note = ""
            face.save()

            # 保存后刷新本批次剩余编号：让同一批次里重复出现的人也能被即时识别
            _refresh_batch_matches(batch)

        elif action == "skip":
            # 跳过：已存在的标记为 exists，未匹配的标记为 skip
            face.status = "exists" if face.matched_person else "skip"
            face.save()

        return redirect(_next_step_url(batch, no))

    return render(request, "face/enroll_step.html", _step_context(batch, face))


@login_required
def enroll_done(request, batch_id):
    """第 3 步：本批次处理完成的汇总页。"""
    batch = get_object_or_404(EnrollBatch, id=batch_id)
    faces = batch.faces.select_related("person", "matched_person").order_by("index_no")
    summary = {
        "saved": [f for f in faces if f.status == "saved"],
        "exists": [f for f in faces if f.status == "exists"],
        "skip": [f for f in faces if f.status == "skip"],
        "pending": [f for f in faces if f.status == "pending"],
    }
    return render(request, "face/enroll_done.html", {"batch": batch, "summary": summary})


# ==================================================================
# 六、人员管理（后期修改 / 删除）
# ==================================================================
@login_required
def people_view(request):
    """人员列表，支持按姓名/工号搜索。"""
    keyword = request.GET.get("q", "").strip()
    people = Person.objects.all()
    if keyword:
        people = people.filter(Q(name__icontains=keyword) | Q(employee_id__icontains=keyword))
    return render(
        request,
        "face/people.html",
        {"people": people, "keyword": keyword, "total": Person.objects.count()},
    )


@login_required
def person_edit(request, pk):
    """修改人员信息：姓名、工号，可选替换人脸照片。"""
    person = get_object_or_404(Person, id=pk)
    error = ""
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        employee_id = request.POST.get("employee_id", "").strip()
        new_photo = request.FILES.get("photo")

        if not name:
            error = "姓名不能为空"
        else:
            person.name = name
            person.employee_id = employee_id
            # 换照片时：先删旧文件，再把新图处理成统一的人脸裁剪图
            if new_photo:
                raw = new_photo.read()
                boxes, image = detect_faces(raw)
                if boxes and image is not None:
                    biggest = max(boxes, key=lambda b: b[2] * b[3])
                    # crop_face 已输出灰度图，无需再处理
                    raw = crop_face(image, biggest) or prepare_upload_image(raw)
                else:
                    # 没检出脸时整张图落盘，同样转灰度压缩
                    raw = prepare_upload_image(raw)
                if person.photo:
                    person.photo.delete(save=False)  # 删除磁盘上的旧照片
                person.photo.save(f"p{person.id}.jpg", ContentFile(raw), save=False)
            person.save()
            return redirect("people")

    return render(request, "face/person_edit.html", {"person": person, "error": error})


@login_required
def person_delete(request, pk):
    """删除人员：只接受 POST，连同照片文件一起删除。"""
    person = get_object_or_404(Person, id=pk)
    if request.method == "POST":
        if person.photo:
            person.photo.delete(save=False)  # 清理磁盘文件，避免残留
        person.delete()
    return redirect("people")


# ==================================================================
# 工具函数
# ==================================================================
def _decode_data_url(data_url):
    """把 data:image/jpeg;base64,xxx 解成字节流；格式不对返回 None。"""
    if not data_url or "," not in data_url:
        return None
    try:
        return base64.b64decode(data_url.split(",", 1)[1])
    except Exception:
        return None


def _enroll_error(request, message):
    """检测失败时回到入库首页并显示错误。"""
    return render(
        request,
        "face/enroll.html",
        {
            "batches": EnrollBatch.objects.all()[:5],
            "person_count": Person.objects.count(),
            "error": message,
        },
    )


def _step_context(batch, face, error=""):
    """组装单个编号编辑页需要的上下文（进度、下一号等）。"""
    total = batch.faces.count()
    return {
        "batch": batch,
        "face": face,
        "total": total,
        # 进度百分比，用于页面进度条
        "percent": int(face.index_no / total * 100) if total else 0,
        "error": error,
        "threshold": SIMILARITY_THRESHOLD,
        # “继续下一位”的跳转地址（已到最后一号时指向完成页）
        "next_url": _next_step_url(batch, face.index_no),
    }


def _next_step_url(batch, no):
    """找到下一个编号的地址；已到最后则跳到完成页。"""
    next_face = (
        batch.faces.filter(index_no__gt=no).order_by("index_no").first()
    )
    if next_face:
        return f"/enroll/batch/{batch.id}/{next_face.index_no}/"
    return f"/enroll/batch/{batch.id}/done/"


def _refresh_batch_matches(batch):
    """
    重新比对本批次中尚未处理的编号。

    场景：一张合影里同一个人出现两次，或先入库了 A，后面的编号又是 A。
    每保存一个人后就刷新一次，后面的编号立刻能提示“人物已存在”，
    不必等到整批结束。
    """
    for face in batch.faces.filter(status="pending"):
        face.crop.open("rb")
        crop_bytes = face.crop.read()
        face.crop.close()
        match = best_match(crop_bytes)
        face.matched_score = match["score"]
        if match["is_match"]:
            face.matched_person = match["person"]
            face.status = "exists"
        face.save()