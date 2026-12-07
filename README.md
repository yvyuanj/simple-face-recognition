# 简易人脸识别系统（Django）

基于 **Django + OpenCV** 的人脸识别系统：浏览器开摄像头抓拍，后端用 Haar 级联检测人脸、LBPH 算法比对身份，识别结果自动写入记录。含一套「上传合影 → 自动数人 → 逐个编号入库」的批量登记流程。

纯本地运行，不依赖云服务，无需 GPU。适合课程设计、课堂演示和轻量门禁原型。

## 技术栈

| 层次 | 选型 |
| --- | --- |
| Web 框架 | Django 4.2（单进程，SQLite） |
| 人脸检测 | OpenCV Haar 级联（模型文件内置在项目中） |
| 人脸比对 | OpenCV LBPH（局部二值模式直方图）人脸识别器 |
| 图像处理 | OpenCV + Pillow + NumPy |
| 前端 | Django 模板 + 原生 JS（`getUserMedia` 调摄像头） |

## 主要功能

- **人脸识别**：浏览器开摄像头 → 抓拍 → 后端比对 → 结果页显示姓名、相似度 → 写入记录
- **批量入库**：上传单人或多人合影，自动检测人数、从左到右编号，逐个确认信息入库
- **两道防重**：人脸比对命中 + 姓名工号查重 + 同批次实时去重，避免同一人重复入库
- **人员管理**：列表搜索、修改姓名工号、换照片、删除（连带清理磁盘文件）
- **记录查询**：按姓名/工号筛选，结果带抓拍图与相似度
- **存储优化**：所有落盘图片统一存为灰度 JPEG，原图压到最长边 1280，体积比彩色原图小 90% 以上

## 运行效果说明

单 Django 进程，包含两条主线：

1. **识别主线**：登录 → 人脸识别页（打开摄像头 → 抓拍）→ 后台比对 → 显示结果 → 写入记录
2. **入库主线**：上传照片/拍照 → 检测照片中人物个数 → 从左到右编号 → 逐个与库中人员比对 → 填写信息入库（已存在的提示"人物已存在"）→ 支持后期修改/删除

## 一、页面与路由

| 页面 | 路由 | 视图 | 模板 |
|---|---|---|---|
| 登录页 | `/login/` | `login_view` | `login.html` |
| 人脸识别页 | `/` | `index_view` | `index.html` |
| 结果页 | `/result/<记录id>/` | `result_view` | `result.html` |
| 识别记录页 | `/records/` | `records_view` | `records.html` |
| 人脸入库页 | `/enroll/` | `enroll_view` | `enroll.html` |
| 入库编号编辑页 | `/enroll/batch/<批次>/<编号>/` | `enroll_step` | `enroll_step.html` |
| 入库完成页 | `/enroll/batch/<批次>/done/` | `enroll_done` | `enroll_done.html` |
| 人员管理页 | `/people/` | `people_view` | `people.html` |
| 修改人员 | `/people/<id>/edit/` | `person_edit` | `person_edit.html` |
| 删除人员 | `/people/<id>/delete/`（POST） | `person_delete` | — |

接口：`/capture/` 接收抓拍图；`/enroll/detect/` 接收上传或拍摄的照片并检测；`/logout/` 退出登录。

## 二、入库流程（重点）

```
上传照片 / 摄像头拍照
        ↓
检测照片中的人脸个数 N（OpenCV Haar 级联）
        ↓
按人脸中心横坐标从左到右编号 1、2、3 …… N
        ↓
逐号进入编辑页：
    ├─ 未命中 → 填写姓名/工号 → 保存入库 → 自动跳到下一号
    ├─ 命中库中已有人员 → 显示“⚠ 人物已存在：张三（相似度 0.79）”
    │        ├─ 跳过，看下一位
    │        └─ 确实是另一个人 → 展开表单强制新建
    └─ 跳过此人
        ↓
全部处理完 → 汇总页（新入库 / 人物已存在 / 已跳过 / 待处理 + 逐号明细）
```

关键点：

- 检测结果一次落库（`EnrollBatch` + `PendingFace`），中途刷新或关页面不会丢失，可从"最近批次"继续处理。
- 编号顺序固定为**从左到右**，与肉眼看到的一致。
- 每个编号都会与底库比对一次；距离小于阈值即判定"库里已有此人"，**不会重复入库**。
- 入库成功后可在「人员管理」中**修改姓名/工号、替换照片、删除**，修改时间会记录在 `updated_at`。

## 三、目录结构

```
简易人脸识别/
├── manage.py                # Django 命令入口
├── init_demo.py             # 初始化演示账号
├── requirements.txt
├── face_system/             # 项目配置（settings/urls/wsgi/asgi）
├── face/                    # 业务应用
│   ├── models.py            # Person 人员、Record 识别记录、EnrollBatch 入库批次、PendingFace 待处理人脸
│   ├── service.py           # Haar 人脸检测 + 裁剪 + LBPH 人脸比对
│   ├── models_data/         # 内置人脸检测模型 haarcascade_frontalface_default.xml
│   ├── views.py             # 识别主线 + 入库主线 + 人员管理视图
│   ├── urls.py              # 路由表
│   ├── admin.py
│   └── templates/face/      # 页面模板 + base 布局
└── media/
    ├── faces/               # 人员登记照（人脸裁剪图）
    ├── captures/            # 识别抓拍照片
    ├── enroll_batches/      # 入库原始照片
    └── pending/             # 入库时裁剪出的人脸小图
```

## 四、运行步骤

依赖已在两个环境验证通过：**Python 3.9**（Django 4.2.30 / OpenCV 4.10）和 **Python 3.12（Anaconda）**（Django 4.2 / OpenCV 5.0）。

1. 安装依赖（如环境已具备可跳过）：

   ```bash
   pip install -r requirements.txt
   ```

   > - 必须是 `opencv-contrib-python-headless`（或 `opencv-contrib-python`），
   >   普通 `opencv-python` 没有 `cv2.face`，LBPH 比对会报错。
   > - 两个 opencv 包不能同时安装，会互相覆盖 `cv2` 目录，装错了要先 `pip uninstall` 另一个。
   > - 若你用的是 Anaconda，确认 `python -c "import cv2; print(cv2.__version__, hasattr(cv2,'face'))"` 第二个值是 `True`。

2. 建表：

   ```bash
   python manage.py makemigrations
   python manage.py migrate
   ```

3. 创建演示账号（用户名 `admin`，密码 `123456`）：

   ```bash
   python init_demo.py
   ```

4. 启动服务（8000 若被其他项目占用，可改用 8001 等空闲端口）：

   ```bash
   python manage.py runserver 127.0.0.1:8000
   ```

5. 浏览器打开 <http://127.0.0.1:8000/>，用 `admin / 123456` 登录。

> 若系统里 `python` 默认指向其他版本，请用目标解释器的完整路径执行，例如
> `D:\anaconda2\python.exe manage.py runserver 127.0.0.1:8000`。

## 五、识别与比对原理

`face/service.py`：

1. **检测**：图片先等比缩到最长边 1200 以内，转灰度 + 直方图均衡，用 Haar 级联找脸；再用 IoU 去重、按面积比过滤小框（抑制背景误检），最后按中心横坐标从左到右排序。
2. **裁剪**：每张脸外扩 18% 边框后裁出，统一缩放到 160×160，存为**灰度** JPEG（质量 85）。
3. **比对**：把底库所有人脸训练成 LBPH 模型，`predict()` 返回最像的人和距离。
   - 距离 ≤ `LBPH_MAX_DISTANCE`（默认 65）判为同一个人；
   - 页面展示的相似度 = `1 - 距离/100`，65 对应 0.35，与 `SIMILARITY_THRESHOLD` 一致。
   - 阈值 65 的依据：实测同一人不同照片约 50~60，不同人约 75 以上。

补充两道防重：

1. **人脸比对**：入库时每个编号都与底库比对，命中则提示"人物已存在"。
2. **信息查重**：保存时若"姓名 + 工号"与库中记录完全相同，直接拦下并提示"人物已存在（信息重复）"，
   不创建新记录；确实需要同名同工号时点"仍然新建"（`force_save`）绕过。
3. **同批次去重**：每保存一个人就刷新本批次剩余编号的比对结果，
   同一张合影里同一个人出现两次也能立刻被发现。
4. **识别主线**：抓拍图先裁出最大的人脸再比对，检不到脸则退回整图。

阈值调整：修改 `service.py` 顶部的 `LBPH_MAX_DISTANCE`（默认 65，调小更严格、调大更宽松）。

### 存储优化：所有落盘图片统一为灰度

| 落盘位置 | 处理方式 | 典型体积 |
| --- | --- | --- |
| `media/faces/`、`media/pending/`（人脸小图） | 裁成 160×160 灰度 JPEG（质量 85） | 4~6 KB |
| `media/enroll_batches/`（入库原始照片） | 灰度 + 最长边压到 1280 + 质量 85 | 1084 KB → 66 KB（省 94%） |
| `media/captures/`（识别抓拍） | 同上 | 约 20~40 KB |

实现只有两个函数，都在 `service.py`：

- `encode_gray_jpeg(image, size=None, max_side=None, quality=85)`：转单通道灰度再编码，灰度图数据量约为彩色图的 1/3；
- `prepare_upload_image(bytes)`：原始照片/抓拍图落盘前的入口，解码 → 灰度 → 限长边 → 压缩。

灰度不影响识别：LBPH 训练时本来就只用灰度（`_to_gray160`），颜色信息从头到尾没参与比对，
所以这一步只省空间、不掉精度。相关常量在 `service.py` 顶部：
`FACE_SAVE_SIZE = 160`、`UPLOAD_MAX_SIDE = 1280`、`JPEG_QUALITY = 85`，觉得小图糊可以调 `UPLOAD_MAX_SIDE`。

注意事项（踩过的坑）：

- **模型文件内置**：OpenCV 5.x 起不再随包提供 `haarcascades` 目录下的 xml，所以模型放在
  `face/models_data/haarcascade_frontalface_default.xml`，代码优先加载项目内置文件。
- **中文路径**：OpenCV 在 Windows 下用本地编码打开文件，遇到中文目录会报
  `Can't open file`。`service.py` 会自动把模型复制到系统临时目录（纯英文路径）再加载。
- **误检抑制**：检测结果会做 IoU 去重、同一竖直位置只留最大框、按面积比过滤小框，
  避免把脖子/衣服或背景纹理当成第二个人。

> 说明：Haar + LBPH 是经典轻量方案，适合课堂演示；光照剧烈变化、侧脸、大角度时准确率会下降。
> 需要更高精度可把 `_train_recognizer` / `best_match` 内部替换为 face_recognition、InsightFace，外部接口不用改。

## 六、注意事项

- 浏览器摄像头（`getUserMedia`）要求在 `localhost` 或 `127.0.0.1` 下访问并授权。
- 删人员时须 POST 且页面有二次确认；删除会同时清理磁盘照片。
- 落盘图片统一是灰度图（省空间），想恢复彩色改 `encode_gray_jpeg` 去掉灰度转换即可。
- 后台管理入口：<http://127.0.0.1:8000/admin/>。