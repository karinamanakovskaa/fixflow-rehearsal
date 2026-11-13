"""Small real images for upload tests, generated with Pillow."""

import io

from PIL import Image


def image_bytes(fmt: str = "PNG", size: tuple[int, int] = (8, 6), color: str = "red") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()


def png(color: str = "red", size: tuple[int, int] = (8, 6)) -> bytes:
    return image_bytes("PNG", size, color)
