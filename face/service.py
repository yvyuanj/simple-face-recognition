"""
人脸检测与人脸比对服务。

一、检测（OpenCV Haar 级联）
    detect_faces(image_bytes) 返回照片中所有人脸的位置框，并按“从左到右”排序，
    这样编号 1、2、3…… 的顺序符合人的直觉。

二、裁剪
    crop_face() 把每张脸从原图里裁出来，四周留一点边，另存为小图，
    后续入库、比对都用这张裁剪图，避免背景干扰。

三、比对（LBPH 局部二值模式直方图）
    1. 所有人脸图统一转灰度、直方图均衡、缩放到 160×160；
    2. 把底库人员训练成 LBPH 模型，predict() 返回“最像的人 + 距离”；
    3. 距离越小越像，小于等于 LBPH_MAX_DISTANCE 判为同一个人（库里已有此人）；
       展示时把距离换算成 0~1 的相似度：score = 1 - 距离/100。

说明：LBPH 对人脸纹理敏感，比直接比像素更能区分不同的人，适合课堂演示。
若需更高精度，可把 _train_recognizer / best_match 内部换成 face_recognition、
InsightFace 等深度模型，外部接口保持不变。
"""
import os
import shutil
import tempfile

import cv2
import numpy as np

from .models import Person

# LBPH 距离阈值：距离越小越像，小于等于该值才判为同一个人。
# 实测参考：同一人不同照片约 50~60，不同人约 75 以上，取 65 作为分界；
# 调小更严格（少误判、可能漏判同一人），调大更宽松。
LBPH_MAX_DISTANCE = 65
# 判定为“同一个人 / 识别成功”的相似度阈值（0~1），由距离阈值换算而来，供页面展示
SIMILARITY_THRESHOLD = round(1 - LBPH_MAX_DISTANCE / 100.0, 2)
# 裁剪人脸时四周外扩的比例，保留一点额头下巴，比对更稳定
CROP_PADDING = 0.18
# 检测时最小人脸尺寸（像素），太小的框通常是误检
MIN_FACE_SIZE = 24
# 检测前把图缩到最长边不超过该值：既提速，也显著减少背景误检
DETECT_MAX_SIDE = 1200
# 相对最大人脸的面积比阈值：小于该比例的框视为误检
AREA_RATIO = 0.25

# ---------- 存储优化：所有落盘图片统一转灰度并压缩 ----------
# 人脸小图边长（像素）：灰度 160×160 约 6~10KB
FACE_SAVE_SIZE = 160
# 原始照片/抓拍图落盘时的最长边上限：超出的等比缩小，避免几张 4K 原图吃掉大量磁盘
UPLOAD_MAX_SIDE = 1280
# JPEG 压缩质量：85 在肉眼几乎无差别的前提下体积最小
JPEG_QUALITY = 85

# Haar 级联分类器只加载一次，后续复用
_cascade = None

# 项目内置的人脸检测模型。
# 注意：OpenCV 5.x 起不再随包提供 haarcascades 目录下的 xml，
# 因此这里优先用项目自带的模型文件，兼容 4.x / 5.x 各版本。
CASCADE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "models_data",
    "haarcascade_frontalface_default.xml",
)


def _cascade_candidates():
    """按优先级给出模型文件候选路径：项目内置优先，其次 OpenCV 自带。"""
    paths = [CASCADE_FILE]
    try:
        paths.append(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))
    except AttributeError:
        pass  # 某些版本没有 cv2.data，忽略
    return paths


def _ascii_accessible_path(path):
    """
    返回一个 OpenCV 能打开的路径。

    OpenCV 在 Windows 上使用本地编码打开文件，遇到中文路径会直接失败
    （报 “Can't open file”）。这里把模型复制到系统临时目录（纯 ASCII）后加载。
    """
    try:
        path.encode("ascii")  # 纯英文路径，直接用
        return path
    except UnicodeEncodeError:
        pass

    cache_dir = os.path.join(tempfile.gettempdir(), "face_cascade_cache")
    try:
        os.makedirs(cache_dir, exist_ok=True)
        dest = os.path.join(cache_dir, os.path.basename(path))
        # 源文件变了（大小不同）就重新复制，否则复用缓存
        if not os.path.exists(dest) or os.path.getsize(dest) != os.path.getsize(path):
            shutil.copyfile(path, dest)
        return dest
    except OSError:
        # 复制失败就退回原路径，交给上层报错
        return path


def _get_cascade():
    """
    加载人脸检测器。

    只要有一个候选文件存在并且能被成功加载，就返回分类器；
    都失败时抛出 RuntimeError，便于页面上看到明确原因而不是 OpenCV 的断言错误。
    """
    global _cascade
    if _cascade is not None:
        return _cascade

    for path in _cascade_candidates():
        if not os.path.exists(path):
            continue
        # 关键：先换成 ASCII 路径，避免中文目录导致 OpenCV 打不开模型
        classifier = cv2.CascadeClassifier(_ascii_accessible_path(path))
        if not classifier.empty():
            _cascade = classifier
            return _cascade

    raise RuntimeError(
        "人脸检测模型加载失败：未找到可用的 haarcascade_frontalface_default.xml。"
        "请确认 face/models_data/ 目录下的模型文件存在且未被损坏。"
    )


# ---------- 一、检测 ----------
def decode_image(image_bytes):
    """把图片字节流解码成 OpenCV 的 BGR 图像；失败返回 None。"""
    if not image_bytes:
        return None
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def _iou(a, b):
    """计算两个框的交并比（IoU），用于去掉重叠的重复检测框。"""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    # 交集区域
    x1 = max(ax, bx)
    y1 = max(ay, by)
    x2 = min(ax + aw, bx + bw)
    y2 = min(ay + ah, by + bh)
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def _same_column(a, b, ratio=0.6):
    """
    判断两个框是否属于同一个人（同一竖直位置附近）。

    规则：两框中心横坐标之差小于较宽框宽度的 ratio 倍，就视为同一个人，
    例如同一张脸的“脸+脖子”被检出两个框时，只保留较大的那个。
    真实并排的两个人中心距离通常大于一个脸宽，不会被误合并。
    """
    ax = a[0] + a[2] / 2.0
    bx = b[0] + b[2] / 2.0
    return abs(ax - bx) < max(a[2], b[2]) * ratio


def _clean_boxes(boxes):
    """
    清洗检测结果：
    1. 按面积从大到小排序，去掉重叠（IoU）和同一人重复框；
    2. 丢弃面积明显偏小的框（相对最大人脸不足 AREA_RATIO 的，多为背景纹理误检）。
    """
    if not boxes:
        return []

    # 先按面积降序，保证先保留“最大最可信”的框
    ordered = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)
    kept = []
    for box in ordered:
        # 与已保留的框重叠太多，或是同一位置的小框，都视为重复
        if any(_iou(box, k) > 0.3 for k in kept):
            continue
        if any(_same_column(box, k) for k in kept):
            continue
        kept.append(box)

    # 以最大人脸面积为基准过滤小框
    max_area = max(b[2] * b[3] for b in kept)
    kept = [b for b in kept if b[2] * b[3] >= max_area * AREA_RATIO]

    # 最后恢复“从左到右”的顺序，作为编号依据
    kept.sort(key=lambda b: b[0] + b[2] / 2.0)
    return kept


def detect_faces(image_bytes):
    """
    检测照片中的所有人脸。

    返回 (boxes, image)：
        boxes：[(x, y, w, h), ...]，原图坐标系，按人脸中心横坐标从左到右排序
        image：解码后的原图（供后续裁剪使用），解码失败时为 None
    """
    image = decode_image(image_bytes)
    if image is None:
        return [], None

    height, width = image.shape[:2]

    # 大图先等比例缩小再检测：速度快，且能抑制背景误检
    scale = 1.0
    if max(height, width) > DETECT_MAX_SIDE:
        scale = DETECT_MAX_SIDE / max(height, width)
        detect_image = cv2.resize(
            image, (int(width * scale), int(height * scale)), interpolation=cv2.INTER_AREA
        )
    else:
        detect_image = image

    # 转灰度 + 直方图均衡，让光照不均的照片也能检出
    gray = cv2.cvtColor(detect_image, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)

    faces = _get_cascade().detectMultiScale(
        gray,
        scaleFactor=1.1,      # 每次缩小 10% 再找，兼顾速度与检出率
        minNeighbors=6,       # 相邻框合并门槛，越大越严格、误检越少
        minSize=(MIN_FACE_SIZE, MIN_FACE_SIZE),
    )

    # 把缩放图上的坐标还原到原图坐标系，供裁剪使用
    boxes = [
        (
            int(x / scale),
            int(y / scale),
            int(w / scale),
            int(h / scale),
        )
        for (x, y, w, h) in faces
    ]

    return _clean_boxes(boxes), image


# ---------- 二、编码与裁剪 ----------
def encode_gray_jpeg(image, size=None, max_side=None, quality=JPEG_QUALITY):
    """
    把 OpenCV 的 BGR 图转成灰度 JPEG 字节流（落盘统一格式）。

    - size      ：指定固定边长，传 (w, h)，用于人脸小图；
    - max_side  ：限制最长边，超出则等比缩小，用于原始照片/抓拍图；
    - quality   ：JPEG 质量，越小体积越小。
    灰度图体积约为彩色图的 1/3~1/2，且 LBPH 识别本身只用灰度，不影响准确率。
    """
    if image is None:
        return None

    # 先转灰度：单通道，直接省掉约 2/3 的颜色数据
    if image.ndim == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image

    # 尺寸处理
    if size:
        gray = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
    elif max_side:
        height, width = gray.shape[:2]
        longest = max(height, width)
        if longest > max_side:
            scale = max_side / longest
            gray = cv2.resize(
                gray,
                (max(1, int(width * scale)), max(1, int(height * scale))),
                interpolation=cv2.INTER_AREA,
            )

    ok, buf = cv2.imencode(".jpg", gray, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    return buf.tobytes() if ok else None


def prepare_upload_image(image_bytes, max_side=UPLOAD_MAX_SIDE):
    """
    原始照片/抓拍图落盘前的处理：转灰度 + 限长边 + 压缩。
    上传的 4K 彩色照片通常 1~3MB，处理后约 100~300KB。
    """
    image = decode_image(image_bytes)
    if image is None:
        return image_bytes  # 解码失败就原样返回，交给后续逻辑报错
    return encode_gray_jpeg(image, max_side=max_side)


def crop_face(image, box, padding=CROP_PADDING):
    """
    按人脸框裁剪出小图，返回灰度 JPEG 字节流。
    padding 表示四周各外扩为人脸宽/高的比例。
    """
    x, y, w, h = box
    # 计算外扩后的边界，并限制在图片范围内
    pad_w = int(w * padding)
    pad_h = int(h * padding)
    height, width = image.shape[:2]
    x0 = max(0, x - pad_w)
    y0 = max(0, y - pad_h)
    x1 = min(width, x + w + pad_w)
    y1 = min(height, y + h + pad_h)

    crop = image[y0:y1, x0:x1]
    # 统一缩放到固定尺寸并存为灰度 JPEG：体积小、展示清晰、比对时再统一缩放
    return encode_gray_jpeg(crop, size=(FACE_SAVE_SIZE, FACE_SAVE_SIZE))


# ---------- 三、特征与比对（LBPH 人脸识别器） ----------
def _to_gray160(image_bytes):
    """把图片转成 160×160 的灰度图（LBPH 的统一输入格式）。"""
    image = decode_image(image_bytes)
    if image is None:
        return None
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # 直方图均衡：减弱光照差异，让同一人在不同光线下更稳定
    gray = cv2.equalizeHist(gray)
    return cv2.resize(gray, (160, 160), interpolation=cv2.INTER_AREA)


def _person_reference_bytes(person):
    """
    取某个人员的比对参照图：
    优先从原登记照中检出人脸并取最大的一张裁剪图；
    检不出来（或本身已是裁剪小图）就直接用原图。
    """
    try:
        person.photo.open("rb")
        raw = person.photo.read()
    except Exception:
        return None
    finally:
        person.photo.close()

    boxes, image = detect_faces(raw)
    if boxes and image is not None:
        # 多张脸时取面积最大的那个作为本人
        biggest = max(boxes, key=lambda b: b[2] * b[3])
        cropped = crop_face(image, biggest)
        if cropped:
            return cropped
    return raw


def _train_recognizer(exclude_ids=()):
    """
    用底库所有人员的人脸训练一个 LBPH 识别器。

    LBPH（局部二值模式直方图）对人脸纹理敏感，比直接比像素更能区分不同的人；
    predict() 返回 (标签, 距离)，距离越小越像。
    返回 (recognizer, {标签: Person})；底库为空时返回 (None, {})。
    """
    images = []
    labels = []
    mapping = {}  # 模型标签 -> Person，训练时用连续下标，避免 id 不连续的问题

    for person in Person.objects.exclude(id__in=exclude_ids):
        ref_bytes = _person_reference_bytes(person)
        if not ref_bytes:
            continue
        gray = _to_gray160(ref_bytes)
        if gray is None:
            continue
        label = len(images)
        images.append(gray)
        labels.append(label)
        mapping[label] = person

    if not images:
        return None, {}

    recognizer = cv2.face.LBPHFaceRecognizer_create()
    recognizer.train(images, np.array(labels, dtype=np.int32))
    return recognizer, mapping


def _distance_to_score(distance):
    """把 LBPH 距离换算成 0~1 的相似度，方便页面展示（距离 0 → 1.0）。"""
    return round(max(0.0, 1.0 - distance / 100.0), 4)


def best_match(face_bytes, exclude_ids=()):
    """
    拿一张人脸图与底库比对。

    返回 dict：
        person    : 命中的人员（距离超过阈值则为 None）
        score     : 相似度 0~1（越大越像）
        distance  : LBPH 原始距离（越小越像）
        is_match  : 是否判定为“库里已有此人”
    底库为空时 person=None、is_match=False。
    """
    probe = _to_gray160(face_bytes)
    if probe is None:
        return {"person": None, "score": 0.0, "distance": None, "is_match": False}

    recognizer, mapping = _train_recognizer(exclude_ids)
    if recognizer is None:
        return {"person": None, "score": 0.0, "distance": None, "is_match": False}

    label, distance = recognizer.predict(probe)
    distance = float(distance)
    person = mapping.get(label)
    is_match = person is not None and distance <= LBPH_MAX_DISTANCE

    return {
        "person": person if is_match else None,
        "score": _distance_to_score(distance),
        "distance": round(distance, 2),
        "is_match": is_match,
    }


# ---------- 识别主线使用的整图比对 ----------
def compare_with_database(capture_path):
    """
    用抓拍图与底库比对（识别主线调用）。

    先检测抓拍图中的人脸，取面积最大的一张裁剪后比对；检不到人脸就退回整图。

    返回 dict：best_person / best_score / result / matches
        matches: [(Person, 相似度), ...]，已按相似度从高到低排序
    """
    with open(capture_path, "rb") as f:
        raw = f.read()

    # 尽量用“人脸区域”作为比对依据
    boxes, image = detect_faces(raw)
    if boxes and image is not None:
        biggest = max(boxes, key=lambda b: b[2] * b[3])
        probe_bytes = crop_face(image, biggest) or raw
    else:
        probe_bytes = raw

    probe = _to_gray160(probe_bytes)
    if probe is None:
        return {"best_person": None, "best_score": 0.0, "result": "unknown", "matches": []}

    recognizer, mapping = _train_recognizer()
    if recognizer is None:
        return {"best_person": None, "best_score": 0.0, "result": "unknown", "matches": []}

    # 1:1 逐个算出距离，得到排名列表
    matches = []
    for label, person in mapping.items():
        one = cv2.face.LBPHFaceRecognizer_create()
        one.train([_to_gray160(_person_reference_bytes(person))], np.array([label], dtype=np.int32))
        _, distance = one.predict(probe)
        matches.append((person, _distance_to_score(float(distance))))

    matches.sort(key=lambda item: item[1], reverse=True)
    label, distance = recognizer.predict(probe)
    best_person = mapping.get(label)
    best_score = _distance_to_score(float(distance))
    result = "success" if best_person and distance <= LBPH_MAX_DISTANCE else "unknown"

    return {
        "best_person": best_person if result == "success" else None,
        "best_score": best_score,
        "result": result,
        "matches": matches,
    }