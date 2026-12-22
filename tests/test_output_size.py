"""生成した PDF は原本よりかなり大きくならない。印のフォントと墨消しの画像が膨らんでいた。"""
import os
from types import SimpleNamespace

import fitz
import pytest

from lexcrew_pdf.stamp import (
    PageNumberStyle,
    stamp_sources_to_pdf,
    yu_mincho_path,
)

# 印のフォントは部分埋め込みで数百 KB 足される。スキャン1枚の原本との差はこの範囲。
_SCAN_EXTRA = 300_000
# 墨消しと白黒はページ画像を描き直す。書き直した画像を圧縮した分まで許す。
_IMAGE_EXTRA = 700_000


def _scan_jpg(path) -> int:
    """スキャン風の JPEG を置いて、その大きさを返す。"""
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    y = 60.0
    while y < 800:
        x = 50.0
        while x < 500:
            page.insert_text((x, y), "Lorem ipsum dolor sit amet consectetur")
            x += 160
        y += 16
    page.get_pixmap(dpi=150).save(str(path), output="jpg", jpg_quality=85)
    document.close()
    return os.path.getsize(str(path))


def _text_pdf(path, pages: int = 3) -> int:
    document = fitz.open()
    for _ in range(pages):
        page = document.new_page(width=595, height=842)
        y = 60.0
        while y < 800:
            x = 50.0
            while x < 500:
                page.insert_text((x, y), "Lorem ipsum dolor sit amet consectetur")
                x += 160
            y += 16
    document.save(str(path))
    document.close()
    return os.path.getsize(str(path))


def _plain(text: str) -> str:
    return text.replace("\xa0", " ")


def _stamp_area_is_red(page) -> bool:
    """右上の印が赤く描かれているか。"""
    rect = fitz.Rect(page.rect.width - 160, 0, page.rect.width, 90)
    pixmap = page.get_pixmap(clip=rect, dpi=150)
    step = pixmap.n
    samples = pixmap.samples
    for i in range(0, len(samples), step):
        if samples[i] > 150 and samples[i + 1] < 120 and samples[i + 2] < 120:
            return True
    return False


@pytest.fixture(autouse=True)
def _need_stamp_font():
    if not os.path.isfile(yu_mincho_path()):
        pytest.skip("游明朝がありません")


def test_scan_jpg_stays_close_to_the_original(tmp_path):
    original = _scan_jpg(tmp_path / "scan.jpg")
    data = stamp_sources_to_pdf([str(tmp_path / "scan.jpg")], "甲第１号証")
    assert len(data) <= original + _SCAN_EXTRA


def test_text_pdf_stays_close_to_the_original(tmp_path):
    original = _text_pdf(tmp_path / "text.pdf")
    data = stamp_sources_to_pdf([str(tmp_path / "text.pdf")], "甲第１号証")
    assert len(data) <= original + _SCAN_EXTRA


def test_masked_scan_stays_close_to_the_original(tmp_path):
    original = _scan_jpg(tmp_path / "scan.jpg")
    mask = SimpleNamespace(source=0, page=0, x=50, y=100, w=495, h=60)
    data = stamp_sources_to_pdf([str(tmp_path / "scan.jpg")], "甲第１号証", masks=(mask,))
    assert len(data) <= original + _IMAGE_EXTRA


def test_grayscale_scan_stays_close_to_the_original(tmp_path):
    original = _scan_jpg(tmp_path / "scan.jpg")
    data = stamp_sources_to_pdf([str(tmp_path / "scan.jpg")], "甲第１号証", grayscale=True)
    assert len(data) <= original + _IMAGE_EXTRA


def test_stamp_and_page_numbers_still_draw(tmp_path):
    _text_pdf(tmp_path / "text.pdf")
    data = stamp_sources_to_pdf(
        [str(tmp_path / "text.pdf")],
        "甲第１号証",
        page_numbers=PageNumberStyle(True),
    )
    document = fitz.open(stream=data, filetype="pdf")
    assert "甲第１号証" in document[0].get_text()
    assert "1 / 3" in _plain(document[0].get_text())
    assert "2 / 3" in _plain(document[1].get_text())
    assert _stamp_area_is_red(document[0])
    document.close()


def test_masked_part_stays_black_and_unreadable(tmp_path):
    _scan_jpg(tmp_path / "scan.jpg")
    mask = SimpleNamespace(source=0, page=0, x=50, y=100, w=495, h=60)
    data = stamp_sources_to_pdf([str(tmp_path / "scan.jpg")], "甲第１号証", masks=(mask,))
    document = fitz.open(stream=data, filetype="pdf")
    inside = fitz.Rect(60, 108, 535, 152)
    assert document[0].get_text(clip=inside).strip() == ""
    assert max(document[0].get_pixmap(clip=inside, dpi=120).samples) == 0
    document.close()
