import os
import uuid
from werkzeug.utils import secure_filename
from flask import current_app


def allowed_file(filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in current_app.config["ALLOWED_EXTENSIONS"]


def save_product_image(file_storage):
    """
    Lưu ảnh sản phẩm admin upload vào uploads/products/.
    Trả về tên file đã lưu (để ghi vào cột image_filename, với image_source='upload'),
    hoặc None nếu không có file hợp lệ.
    """
    if not file_storage or file_storage.filename == "":
        return None

    if not allowed_file(file_storage.filename):
        raise ValueError("Định dạng ảnh không hợp lệ. Chỉ chấp nhận: png, jpg, jpeg, webp")

    ext = file_storage.filename.rsplit(".", 1)[-1].lower()
    # Đặt tên file ngẫu nhiên để tránh trùng và tránh lộ tên gốc
    filename = secure_filename(f"{uuid.uuid4().hex}.{ext}")

    upload_folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_folder, exist_ok=True)
    file_storage.save(os.path.join(upload_folder, filename))

    return filename


def delete_product_image(filename):
    """Xóa ảnh cũ khi cập nhật/xóa sản phẩm (chỉ áp dụng ảnh trong uploads/, không đụng ảnh mặc định)."""
    if not filename:
        return
    upload_folder = current_app.config["UPLOAD_FOLDER"]
    path = os.path.join(upload_folder, filename)
    if os.path.exists(path):
        os.remove(path)


def save_logo_image(file_storage):
    """Lưu logo cửa hàng vào uploads/system/. Trả về tên file hoặc None."""
    if not file_storage or file_storage.filename == "":
        return None
    if not allowed_file(file_storage.filename):
        raise ValueError("Định dạng logo không hợp lệ. Chỉ chấp nhận: png, jpg, jpeg, webp")
    ext = file_storage.filename.rsplit(".", 1)[-1].lower()
    filename = secure_filename(f"logo-{uuid.uuid4().hex[:12]}.{ext}")
    folder = current_app.config["SYSTEM_UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    file_storage.save(os.path.join(folder, filename))
    return filename


def delete_logo_image(filename):
    if not filename:
        return
    path = os.path.join(current_app.config["SYSTEM_UPLOAD_FOLDER"], filename)
    if os.path.exists(path):
        os.remove(path)


# ---------- Ảnh / video đính kèm đánh giá ----------
REVIEW_IMAGE_EXT = {"jpg", "jpeg", "png", "webp"}
REVIEW_VIDEO_EXT = {"mp4", "webm"}


def _sniff(head, kind):
    """Kiểm tra nội dung thật của file (không tin đuôi file): trả về đuôi chuẩn hoặc None."""
    if kind == "image":
        if head[:3] == b"\xff\xd8\xff":
            return "jpg"
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return "png"
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            return "webp"
    else:
        if head[4:8] == b"ftyp":
            return "mp4"
        if head[:4] == b"\x1a\x45\xdf\xa3":
            return "webm"
    return None


def save_review_media(file_storage, kind):
    """Lưu 1 ảnh hoặc video của đánh giá vào uploads/reviews/. Trả về tên file; ném ValueError (tiếng Việt) nếu không hợp lệ."""
    cfg = current_app.config
    ext_ok = REVIEW_IMAGE_EXT if kind == "image" else REVIEW_VIDEO_EXT
    limit = cfg["REVIEW_MAX_IMAGE_BYTES"] if kind == "image" else cfg["REVIEW_MAX_VIDEO_BYTES"]
    name = file_storage.filename or ""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    label = "Ảnh" if kind == "image" else "Video"
    if ext not in ext_ok:
        raise ValueError(f"{label} không đúng định dạng (chấp nhận: {', '.join(sorted(ext_ok))}).")
    head = file_storage.stream.read(16)
    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    real_ext = _sniff(head, kind)
    if not real_ext:
        raise ValueError(f"{label} \"{name}\" không phải file {('ảnh' if kind == 'image' else 'video')} hợp lệ.")
    if size > limit:
        raise ValueError(f"{label} \"{name}\" quá lớn (tối đa {limit // (1024 * 1024)}MB).")
    folder = cfg["REVIEW_UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    filename = f"{uuid.uuid4().hex}.{real_ext}"
    file_storage.save(os.path.join(folder, filename))
    return filename


def delete_review_media(filename):
    if not filename:
        return
    path = os.path.join(current_app.config["REVIEW_UPLOAD_FOLDER"], os.path.basename(filename))
    if os.path.exists(path):
        os.remove(path)
