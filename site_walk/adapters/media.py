"""图片适配器：校验、裁缩略图、落盘和受控读取。"""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(__file__).resolve().parents[2]
UPLOAD_DIR = ROOT / "data" / "uploads"
SAMPLE_DIR = ROOT / "assets" / "sample-photos"
SAMPLE_THUMB_DIR = SAMPLE_DIR / "thumbs"
MAX_BYTES = 8 * 1024 * 1024
MAX_SIDE = 1600
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


class ImageError(ValueError):
    """可纠正的图片格式或大小错误。"""


def _open(data: bytes) -> Image.Image:
    if not data:
        raise ImageError("上传文件为空。")
    if len(data) > MAX_BYTES:
        raise ImageError("图片不能超过 8 MB。")
    try:
        probe = Image.open(io.BytesIO(data))
        if probe.format not in ALLOWED_FORMATS:
            raise ImageError("仅支持 JPG、PNG 或 WebP 图片。")
        probe.verify()
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ImageError("不是可读取的图片，请上传 JPG、PNG 或 WebP。") from exc
    try:
        image: Image.Image = Image.open(io.BytesIO(data))
        image = ImageOps.exif_transpose(image)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ImageError("图片内容无法解码。") from exc
    return image


def _thumb(image: Image.Image) -> Image.Image:
    copy = image.copy()
    copy.thumbnail((720, 540), Image.Resampling.LANCZOS)
    return copy


def prepare_upload(data: bytes, original_name: str = "") -> dict[str, Any]:
    image = _open(data)
    image = image.convert("RGB")
    image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    stem = uuid4().hex[:12]
    name = f"{stem}.jpg"
    thumb_name = f"{stem}-thumb.jpg"
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    full_path = UPLOAD_DIR / name
    thumb_path = UPLOAD_DIR / thumb_name
    image.save(full_path, "JPEG", quality=86, optimize=True)
    _thumb(image).save(thumb_path, "JPEG", quality=82, optimize=True)
    digest = hashlib.sha256(full_path.read_bytes()).hexdigest()
    return {
        "file_name": name,
        "thumb_name": thumb_name,
        "source": "upload",
        "sha256": digest,
        "width": image.width,
        "height": image.height,
        "byte_size": full_path.stat().st_size,
        "original_name": Path(original_name or "photo").name[:120],
    }


def ensure_sample_thumbs() -> None:
    SAMPLE_THUMB_DIR.mkdir(parents=True, exist_ok=True)
    for source in SAMPLE_DIR.glob("*.jpg"):
        target = SAMPLE_THUMB_DIR / f"{source.stem}-thumb.jpg"
        if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
            continue
        with Image.open(source) as image:
            converted = image.convert("RGB")
            _thumb(converted).save(target, "JPEG", quality=82, optimize=True)


def sample_photo(name: str) -> dict[str, Any]:
    path = SAMPLE_DIR / name
    if not path.is_file():
        raise ImageError(f"样例照片不存在：{name}")
    with Image.open(path) as image:
        width, height = image.size
    return {
        "file_name": name,
        "thumb_name": f"{Path(name).stem}-thumb.jpg",
        "source": "sample",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "width": width,
        "height": height,
        "byte_size": path.stat().st_size,
        "original_name": name,
    }


def resolve_photo(name: str, *, thumb: bool = False) -> Path | None:
    if not name or Path(name).name != name or not SAFE_NAME.match(name):
        return None
    candidates = []
    if thumb:
        if not name.endswith("-thumb.jpg"):
            return None
        candidates.append(UPLOAD_DIR / name)
        candidates.append(SAMPLE_THUMB_DIR / name)
    else:
        candidates.append(UPLOAD_DIR / name)
        candidates.append(SAMPLE_DIR / name)
    for path in candidates:
        if path.is_file():
            return path
    return None


def photo_url(name: str) -> str:
    return f"/media/{name}" if name else ""


__all__ = [
    "ImageError",
    "UPLOAD_DIR",
    "SAMPLE_DIR",
    "ensure_sample_thumbs",
    "prepare_upload",
    "resolve_photo",
    "sample_photo",
    "photo_url",
]
