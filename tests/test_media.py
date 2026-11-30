import io

import pytest
from PIL import Image

from site_walk.adapters.media import ImageError, ensure_sample_thumbs, prepare_upload, resolve_photo


def test_prepare_upload_normalizes_and_writes_thumb():
    image = Image.new("RGBA", (2000, 1200), (180, 170, 160, 255))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    meta = prepare_upload(buffer.getvalue(), "../../evil.png")
    assert meta["file_name"].endswith(".jpg")
    assert meta["thumb_name"] == f"{meta['file_name'][:-4]}-thumb.jpg"
    assert meta["width"] <= 1600
    assert meta["byte_size"] > 0
    assert meta["sha256"]
    assert meta["original_name"] == "evil.png"
    assert resolve_photo(meta["file_name"])
    assert resolve_photo(meta["thumb_name"], thumb=True)
    assert resolve_photo(meta["file_name"], thumb=True) is None


def test_prepare_upload_rejects_empty_oversize_and_non_image(monkeypatch):
    with pytest.raises(ImageError, match="为空"):
        prepare_upload(b"", "x.jpg")
    monkeypatch.setattr("site_walk.adapters.media.MAX_BYTES", 10)
    with pytest.raises(ImageError, match="8 MB"):
        prepare_upload(b"x" * 11, "x.jpg")
    monkeypatch.setattr("site_walk.adapters.media.MAX_BYTES", 8 * 1024 * 1024)
    with pytest.raises(ImageError, match="不是可读取的图片"):
        prepare_upload(b"not an image", "x.jpg")
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(buffer, "BMP")
    with pytest.raises(ImageError, match="仅支持"):
        prepare_upload(buffer.getvalue(), "x.bmp")


def test_resolve_photo_rejects_path_traversal_and_unknown_names():
    assert resolve_photo("../secret.jpg") is None
    assert resolve_photo("") is None
    assert resolve_photo("missing.jpg") is None


def test_sample_thumbs_are_created_and_resolvable():
    ensure_sample_thumbs()
    assert resolve_photo("sw-003-before-thumb.jpg", thumb=True)
    assert resolve_photo("sw-003-before-thumb.jpg", thumb=False) is None
