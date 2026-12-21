import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PyQt5.QtCore import QRectF  # noqa: E402
from PyQt5.QtGui import QColor, QImage  # noqa: E402

from snapmark.model import Annotation  # noqa: E402
from snapmark.render import make_mosaic, render_crop  # noqa: E402


def make_noise_image(w: int = 400, h: int = 300) -> QImage:
    img = QImage(w, h, QImage.Format_ARGB32)
    for y in range(h):
        for x in range(w):
            img.setPixelColor(
                x,
                y,
                QColor((x * 7 + y * 3) % 256, (x * 3 + y * 11) % 256, (x * 13 + y * 5) % 256),
            )
    return img


def test_crop_maps_pixels():
    img = make_noise_image()
    out = render_crop(img, QRectF(10, 20, 100, 50), 400.0, 300.0, [])
    assert (out.width(), out.height()) == (100, 50)
    assert out.pixelColor(0, 0) == img.pixelColor(10, 20)
    assert out.pixelColor(99, 49) == img.pixelColor(109, 69)


def test_scaled_logical_mapping():
    img = make_noise_image(800, 600)
    out = render_crop(img, QRectF(10, 20, 50, 40), 400.0, 300.0, [])
    assert (out.width(), out.height()) == (100, 80)
    assert out.pixelColor(0, 0) == img.pixelColor(20, 40)


def test_rect_annotation_changes_pixels():
    img = make_noise_image()
    plain = render_crop(img, QRectF(0, 0, 200, 200), 400.0, 300.0, [])
    ann = Annotation(kind="rect", color="#ff3b30", width=4, x1=10, y1=10, x2=150, y2=120)
    marked = render_crop(img, QRectF(0, 0, 200, 200), 400.0, 300.0, [ann])
    diff = sum(
        1
        for y in range(200)
        for x in range(200)
        if plain.pixelColor(x, y) != marked.pixelColor(x, y)
    )
    assert diff > 100
    # untouched area far from the rectangle stays identical
    assert plain.pixelColor(180, 180) == marked.pixelColor(180, 180)


def test_arrow_pen_text_render():
    img = make_noise_image()
    sel = QRectF(0, 0, 200, 200)
    anns = [
        Annotation(kind="arrow", color="#00ff00", width=3, x1=10, y1=180, x2=150, y2=20),
        Annotation(kind="pen", color="#0000ff", width=3, points=[(20, 20), (60, 50), (100, 30)]),
        Annotation(kind="text", color="#ffffff", x1=30, y1=100, text="测试", font_size=18),
    ]
    plain = render_crop(img, sel, 400.0, 300.0, [])
    marked = render_crop(img, sel, 400.0, 300.0, anns)
    diff = sum(
        1
        for y in range(200)
        for x in range(200)
        if plain.pixelColor(x, y) != marked.pixelColor(x, y)
    )
    assert diff > 150


def test_mosaic_pixelates_only_stroke():
    img = make_noise_image()
    sel = QRectF(0, 0, 200, 200)
    mosaic = make_mosaic(img)
    ann = Annotation(kind="mosaic", points=[(80, 80), (120, 80)])
    out = render_crop(img, sel, 400.0, 300.0, [ann], mosaic)
    # inside the mosaic stroke: equals pixelated source
    assert out.pixelColor(100, 80) == mosaic.pixelColor(100, 80)
    assert out.pixelColor(100, 80) != img.pixelColor(100, 80)
    # outside the stroke: untouched source
    assert out.pixelColor(10, 10) == img.pixelColor(10, 10)


def test_annotations_clipped_to_crop():
    img = make_noise_image()
    ann = Annotation(kind="rect", color="#ff3b30", width=3, x1=-30, y1=-30, x2=70, y2=70)
    out = render_crop(img, QRectF(50, 50, 60, 60), 400.0, 300.0, [ann])
    assert (out.width(), out.height()) == (60, 60)
    # right border of the rect lies at output x=20
    assert out.pixelColor(20, 5) != img.pixelColor(70, 55)
    # area outside the rect stays untouched
    assert out.pixelColor(55, 55) == img.pixelColor(105, 105)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
