"""生成した PDF は原本よりかなり大きくならない。印のフォントと墨消しの画像が膨らんでいた。"""
import os
import random
import zlib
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
# 墨消しは画素を描き直すだけ。原本と同じ画素の塊を文字列に書き直して複製するようなことがあってはいけない。
_REWRITTEN_IMAGE_EXTRA = 100_000
# inline 画像の画素として使う値。空白と EI を作らない範囲へ縮める。
_LOW_SIX_BITS = bytes(value & 0x3F for value in range(256))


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


def _inline_image_pdf(path, width: int = 1408, height: int = 1792) -> int:
    """画像を content stream の中に BI ... EI として直接描いた原本を書く。大きさを返す。"""
    rng = random.Random(7)
    rows = []
    for _ in range(height):
        row = []
        for _ in range(width // 64):
            if rng.random() < 0.55:
                row.append(rng.randbytes(192).translate(_LOW_SIX_BITS))
            else:
                row.append(b"\xf5" * 192)
        rows.append(b"".join(row))
    content = (
        b"q 535 0 0 780 30 30 cm BI /W %d /H %d /CS /RGB /BPC 8 ID " % (width, height)
        + b"".join(rows)
        + b" EI Q"
    )
    stream = zlib.compress(content, 6)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << >> /Contents 4 0 R >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        pdf += b"%010d 00000 n \n" % offset
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.write_bytes(bytes(pdf))
    document = fitz.open(stream=bytes(pdf), filetype="pdf")
    drawn = min(document[0].get_pixmap(clip=fitz.Rect(30, 30, 565, 810), dpi=72, alpha=False).samples)
    document.close()
    assert drawn < 100
    return len(pdf)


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


def test_masked_inline_image_stays_close_to_the_original(tmp_path):
    original = _inline_image_pdf(tmp_path / "inline.pdf")
    mask = SimpleNamespace(source=0, page=0, x=100, y=200, w=300, h=120)
    path = str(tmp_path / "inline.pdf")
    plain = stamp_sources_to_pdf([path], "甲第１号証")
    data = stamp_sources_to_pdf([path], "甲第１号証", masks=(mask,))
    assert len(data) <= original + _IMAGE_EXTRA
    assert len(data) <= len(plain) + _REWRITTEN_IMAGE_EXTRA


def test_masked_inline_image_keeps_the_picture(tmp_path):
    _inline_image_pdf(tmp_path / "inline.pdf")
    mask = SimpleNamespace(source=0, page=0, x=100, y=200, w=300, h=120)
    data = stamp_sources_to_pdf([str(tmp_path / "inline.pdf")], "甲第１号証", masks=(mask,))
    document = fitz.open(stream=data, filetype="pdf")
    page = document[0]
    assert max(page.get_pixmap(clip=fitz.Rect(110, 215, 390, 305), dpi=72).samples) == 0
    assert min(page.get_pixmap(clip=fitz.Rect(410, 330, 560, 800), dpi=72).samples) < 100
    document.close()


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
