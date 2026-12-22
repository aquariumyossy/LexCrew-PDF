"""出力フォルダへの書き出し。"""
import hashlib
import os

import fitz
import pytest

from lexcrew_pdf.plan import OutputJob
from lexcrew_pdf.stamp import yu_mincho_path
from lexcrew_pdf.write import write_jobs


def _require_font():
    if not os.path.isfile(yu_mincho_path()):
        pytest.skip("游明朝がありません")


def _use_cjk_font(monkeypatch) -> None:
    if os.path.isfile(yu_mincho_path()):
        return
    fallback = "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"
    if not os.path.isfile(fallback):
        pytest.skip("游明朝がありません")
    monkeypatch.setattr("lexcrew_pdf.stamp.yu_mincho_path", lambda: fallback)


def _pdf(path, text):
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 72), text)
    document.save(path)
    document.close()


def _job(folder, name, stamp, filename, text="BODY"):
    path = folder / name
    _pdf(path, text)
    return OutputJob(
        number=1,
        sources=(str(path),),
        stamp=stamp,
        filename=filename,
        rotation=0,
        split_a4=False,
        pages=None,
    )


def test_two_jobs_are_written_and_recorded(tmp_path):
    _require_font()
    jobs = (
        _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf", "ONE"),
        _job(tmp_path, "b.pdf", "甲第２号証", "甲002：契約.pdf", "TWO"),
    )
    result = write_jobs(tmp_path, jobs, last_written=())
    dest = tmp_path / "LexCrew-PDF-Downloads"
    assert (dest / "甲001：契約.pdf").is_file()
    assert (dest / "甲002：契約.pdf").is_file()
    assert set(result["keep"]) == {"甲001：契約.pdf", "甲002：契約.pdf"}


def test_wrong_typed_style_and_page_numbers_raise_before_writing(tmp_path):
    _require_font()
    numbers_dict = {
        "enabled": True,
        "color": (0.0, 0.0, 1.0),
        "size": 16,
        "font": "mincho",
        "place": "left",
        "pattern": "n/N",
    }
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf", "ONE")
    dest = tmp_path / "LexCrew-PDF-Downloads"

    write_jobs(tmp_path, (job,), last_written=())
    previous = dest / job.filename
    assert previous.is_file()
    stale = dest / "甲009：古い.pdf"
    stale.write_bytes(b"stale")
    previous_bytes = previous.read_bytes()
    stale_bytes = stale.read_bytes()
    last_written = (previous.name, stale.name)

    with pytest.raises(ValueError, match="頁番号"):
        write_jobs(tmp_path, (job,), last_written=last_written, page_numbers=numbers_dict)
    with pytest.raises(ValueError, match="頁番号"):
        write_jobs(tmp_path, (job,), last_written=last_written, page_numbers=True)
    with pytest.raises(ValueError, match="印"):
        write_jobs(tmp_path, (job,), last_written=last_written, style={})
    with pytest.raises(ValueError, match="印"):
        write_jobs(
            tmp_path, (job,), last_written=last_written,
            style={"color": "#0000ff", "size": 11, "font": "mincho"},
        )
    assert previous.read_bytes() == previous_bytes
    assert stale.read_bytes() == stale_bytes


def test_wrong_typed_style_raises_when_stamp_is_off(tmp_path):
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf", "ONE")
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    previous = dest / job.filename
    stale = dest / "甲009：古い.pdf"
    previous.write_bytes(b"previous")
    stale.write_bytes(b"stale")
    previous_bytes = previous.read_bytes()
    stale_bytes = stale.read_bytes()
    last_written = (previous.name, stale.name)

    with pytest.raises(ValueError, match="印"):
        write_jobs(
            tmp_path, (job,), last_written=last_written, style={}, stamp_enabled=False,
        )

    assert previous.read_bytes() == previous_bytes
    assert stale.read_bytes() == stale_bytes


def test_wrong_typed_style_with_no_jobs_preserves_previous_output(tmp_path):
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    previous = dest / "甲001：契約.pdf"
    previous.write_bytes(b"previous")
    before = hashlib.sha256(previous.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="印"):
        write_jobs(
            tmp_path, (), last_written=(previous.name,), style={}, stamp_enabled=False,
        )

    assert previous.is_file()
    assert hashlib.sha256(previous.read_bytes()).hexdigest() == before


def test_one_corrupt_file_does_not_stop_the_other(tmp_path):
    _require_font()
    good = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf", "ONE")
    bad_path = tmp_path / "bad.pdf"
    bad_path.write_bytes(b"not a pdf")
    previous = tmp_path / "LexCrew-PDF-Downloads" / "甲002：契約.pdf"
    previous.parent.mkdir(parents=True)
    previous.write_bytes(b"%PDF-old")
    bad = OutputJob(2, (str(bad_path),), "甲第２号証", "甲002：契約.pdf", 0, False, None)
    result = write_jobs(tmp_path, (good, bad), last_written=("甲002：契約.pdf",))
    dest = tmp_path / "LexCrew-PDF-Downloads"
    assert not (dest / "甲001：契約.pdf").exists()
    assert previous.read_bytes() == b"%PDF-old"
    assert result["written"] == []
    assert result["deleted"] == ()
    assert len(result["errors"]) == 1
    assert str(bad_path) not in result["errors"][0]["message"]
    assert "Errno" not in result["errors"][0]["message"]


def test_names_missing_from_last_written_are_deleted(tmp_path):
    _require_font()
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    stale = dest / "甲009：古い.pdf"
    stale.write_bytes(b"old")
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf")
    write_jobs(tmp_path, (job,), last_written=("甲009：古い.pdf", "甲001：契約.pdf"))
    assert not stale.exists()
    assert (dest / "甲001：契約.pdf").is_file()


def test_unrelated_pdf_is_kept(tmp_path):
    _require_font()
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    note = dest / "メモ.pdf"
    note.write_bytes(b"keep")
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf")
    write_jobs(tmp_path, (job,), last_written=())
    assert note.read_bytes() == b"keep"


def test_orphan_writing_file_is_removed_on_the_next_run(tmp_path):
    _require_font()
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    orphan = dest / "甲001：契約.pdf.writing"
    orphan.write_bytes(b"partial")
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf")
    write_jobs(tmp_path, (job,), last_written=())
    assert not orphan.exists()


def test_dotdot_filename_is_rejected(tmp_path):
    _require_font()
    source = tmp_path / "a.pdf"
    _pdf(source, "BODY")
    job = OutputJob(1, (str(source),), "甲第１号証", "../逃げる.pdf", 0, False, None)
    with pytest.raises(ValueError):
        write_jobs(tmp_path, (job,), last_written=())
    assert not any(tmp_path.rglob("逃げる.pdf"))


def test_running_twice_matches(tmp_path):
    _require_font()
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf", "SAME")
    first = write_jobs(tmp_path, (job,), last_written=())
    second = write_jobs(tmp_path, (job,), last_written=first["keep"])
    assert second["keep"] == first["keep"]
    assert second["errors"] == []
    document = fitz.open(tmp_path / "LexCrew-PDF-Downloads" / "甲001：契約.pdf")
    try:
        assert document.page_count == 1
        assert "SAME" in document[0].get_text("text")
        assert "甲第１号証" in document[0].get_text("text")
    finally:
        document.close()


def test_missing_font_leaves_the_destination_unchanged(tmp_path, monkeypatch):
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    previous = dest / "甲001：契約.pdf"
    previous.write_bytes(b"stay")
    monkeypatch.setattr("lexcrew_pdf.stamp.yu_mincho_path", lambda: str(tmp_path / "missing.ttf"))
    source = tmp_path / "a.pdf"
    _pdf(source, "BODY")
    job = OutputJob(1, (str(source),), "甲第１号証", "甲001：契約.pdf", 0, False, None)
    from lexcrew_pdf.stamp import StampFontMissing

    with pytest.raises(StampFontMissing):
        write_jobs(tmp_path, (job,), last_written=("甲001：契約.pdf",))
    assert previous.read_bytes() == b"stay"


def test_series_switch_deletes_the_old_kou_file(tmp_path):
    _require_font()
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    old = dest / "甲001：契約.pdf"
    old.write_bytes(b"old")
    job = _job(tmp_path, "a.pdf", "乙第１号証", "乙001：契約.pdf", "OTSU")
    write_jobs(tmp_path, (job,), last_written=("甲001：契約.pdf",))
    assert not old.exists()
    assert (dest / "乙001：契約.pdf").is_file()


def test_grayscale_write_leaves_the_source_and_keeps_a_red_stamp(tmp_path):
    _require_font()
    source = tmp_path / "color.pdf"
    document = fitz.open()
    page = document.new_page(width=400, height=400)
    page.draw_rect(fitz.Rect(40, 80, 140, 180), color=(1, 0, 0), fill=(1, 0, 0), width=0)
    document.save(source)
    document.close()
    before = source.read_bytes()
    job = OutputJob(1, (str(source),), "甲第１号証", "甲001：色.pdf", 0, False, None)
    write_jobs(tmp_path, (job,), last_written=(), grayscale=True)
    assert source.read_bytes() == before
    written = fitz.open(tmp_path / "LexCrew-PDF-Downloads" / "甲001：色.pdf")
    try:
        drawings = written[0].get_drawings()
        assert any(
            item.get("color") and item["color"][0] > 0.8 and item["color"][1] < 0.2 and item["color"][2] < 0.2
            for item in drawings
        )
        fills = [item.get("fill") for item in drawings if item.get("fill")]
        assert fills
        assert abs(fills[0][0] - fills[0][1]) < 0.05
        assert abs(fills[0][1] - fills[0][2]) < 0.05
    finally:
        written.close()


def _pages(path, texts):
    document = fitz.open()
    for text in texts:
        page = document.new_page(width=595, height=842)
        page.insert_text((72, 72), text)
    document.save(path)
    document.close()


def _red_rect(page):
    found = []
    for drawing in page.get_drawings():
        color = drawing.get("color")
        if color and len(color) >= 3 and color[0] > 0.8 and color[1] < 0.2 and color[2] < 0.2:
            found.append(drawing["rect"])
    return found


def test_merged_branch_file_stamps_each_branch_and_leaves_other_files(tmp_path):
    _require_font()
    from lexcrew_pdf.session import Session

    first = tmp_path / "契約.pdf"
    second = tmp_path / "領収.pdf"
    _pages(first, ("ONEA", "ONEB"))
    _pdf(second, "TWO")
    before_first = first.read_bytes()
    before_second = second.read_bytes()
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    note = dest / "メモ.pdf"
    note.write_bytes(b"keep")
    session = Session(tmp_path)
    session.add_file(1, 0, str(first))
    session.add_branch(1)
    session.add_file(1, 1, str(second))
    session.set_title(1, "契約", 0)
    session.set_title(1, "領収", 1)
    session.rotate(1, 1)
    session.set_stamp_offset(1, 1, -40, 0)
    session.set_merge_branches(True)
    result = session.generate()
    assert result["ok"] is True
    names = {path.name for path in dest.glob("*.pdf")}
    assert names == {"甲001-1~2 契約.pdf", "メモ.pdf"}
    assert not list(dest.glob("*.writing"))
    assert note.read_bytes() == b"keep"
    assert first.read_bytes() == before_first
    assert second.read_bytes() == before_second
    document = fitz.open(dest / "甲001-1~2 契約.pdf")
    try:
        assert document.page_count == 3
        assert "甲第１号証の１" in document[0].get_text("text")
        assert "の２" not in document[0].get_text("text")
        assert "ONEA" in document[0].get_text("text")
        assert "号証" not in document[1].get_text("text")
        assert "ONEB" in document[1].get_text("text")
        assert "甲第１号証の２" in document[2].get_text("text")
        assert "TWO" in document[2].get_text("text")
        first_box = _red_rect(document[0])
        second_box = _red_rect(document[2])
        assert len(first_box) == 1
        assert len(second_box) == 1
        assert _red_rect(document[1]) == []
        assert abs((first_box[0].x0 - second_box[0].x0) - 40) < 1.5
    finally:
        document.close()


def test_output_is_only_under_shoko(tmp_path):
    _require_font()
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001：契約.pdf")
    write_jobs(tmp_path, (job,), last_written=())
    assert (tmp_path / "LexCrew-PDF-Downloads" / "甲001：契約.pdf").is_file()
    assert not (tmp_path / "甲001：契約.pdf").exists()


def test_stamp_off_writes_the_title_keeps_other_files_and_drops_the_old_name(tmp_path, monkeypatch):
    from lexcrew_pdf.session import Session

    source = tmp_path / "契約書.pdf"
    other = tmp_path / "同じ書名.pdf"
    _pdf(source, "BODY")
    _pdf(other, "ALSO")
    monkeypatch.setattr("lexcrew_pdf.stamp.yu_mincho_path", lambda: str(tmp_path / "missing.ttf"))
    session = Session(tmp_path)
    session.add_file(1, 0, str(source))
    session.set_title(1, "契約書", 0)
    session.add_file(2, 0, str(other))
    session.set_title(2, "契約書", 0)
    session.set_stamp_enabled(False)
    from dataclasses import replace

    session.layout = replace(session.layout, last_written=("甲001 契約書.pdf",))
    dest = tmp_path / "LexCrew-PDF-Downloads"
    old = dest / "甲001 契約書.pdf"
    old.write_bytes(b"old-numbered")
    note = dest / "メモ.pdf"
    note.write_bytes(b"keep")
    result = session.generate()
    assert result["ok"] is True
    assert (dest / "契約書.pdf").is_file()
    assert (dest / "契約書 (2).pdf").is_file()
    assert not old.exists()
    assert note.read_bytes() == b"keep"
    assert not list(dest.glob("*.writing"))
    assert set(session.layout.last_written) == {"契約書.pdf", "契約書 (2).pdf"}
    document = fitz.open(dest / "契約書.pdf")
    try:
        assert "BODY" in document[0].get_text("text")
        assert "甲" not in document[0].get_text("text")
        assert _red_rect(document[0]) == []
    finally:
        document.close()
    session.set_title(2, "領収書", 0)
    again = session.generate()
    assert again["ok"] is True
    assert not (dest / "契約書 (2).pdf").exists()
    assert (dest / "契約書.pdf").is_file()
    assert (dest / "領収書.pdf").is_file()
    assert note.read_bytes() == b"keep"
    assert set(session.layout.last_written) == {"契約書.pdf", "領収書.pdf"}


def test_fixed_template_writes_that_text_and_a_title_filename(tmp_path, monkeypatch):
    _use_cjk_font(monkeypatch)
    from lexcrew_pdf.session import Session

    source = tmp_path / "説明.pdf"
    _pages(source, ("LEFT", "RIGHT"))
    session = Session(tmp_path)
    session.set_series("参考資料")
    session.add_file(1, 0, str(source))
    session.set_title(1, "説明", 0)
    result = session.generate()
    assert result["ok"] is True
    dest = tmp_path / "LexCrew-PDF-Downloads" / "説明.pdf"
    assert dest.is_file()
    assert set(session.layout.last_written) == {"説明.pdf"}
    document = fitz.open(dest)
    try:
        assert document.page_count == 2
        assert "参考資料" in document[0].get_text("text")
        assert "LEFT" in document[0].get_text("text")
        assert "参考資料" not in document[1].get_text("text")
        assert "RIGHT" in document[1].get_text("text")
        assert _red_rect(document[0])
        assert _red_rect(document[1]) == []
    finally:
        document.close()


def test_stamp_off_still_masks_and_numbers_pages_when_the_font_exists(tmp_path, monkeypatch):
    _use_cjk_font(monkeypatch)
    from lexcrew_pdf.session import Session
    from lexcrew_pdf.stamp import PageNumberStyle

    source = tmp_path / "secret.pdf"
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    page.insert_text((72, 120), "SECRET")
    page.insert_text((72, 240), "VISIBLE")
    document.new_page(width=595, height=842)
    document[1].insert_text((72, 120), "NEXT")
    document.save(source)
    document.close()
    opened = fitz.open(source)
    try:
        word = [item for item in opened[0].get_text("words") if item[4] == "SECRET"][0]
    finally:
        opened.close()
    session = Session(tmp_path)
    session.add_file(1, 0, str(source))
    session.set_title(1, "秘密", 0)
    session.add_mask(1, 0, 0, 0, 0, word[0], word[1], word[2] - word[0], word[3] - word[1])
    session.set_stamp_enabled(False)
    from dataclasses import replace

    session.layout = replace(session.layout, page_numbers=PageNumberStyle(enabled=True))
    result = session.generate()
    assert result["ok"] is True
    written = fitz.open(tmp_path / "LexCrew-PDF-Downloads" / "秘密.pdf")
    try:
        first = written[0].get_text("text")
        second = written[1].get_text("text")
        assert "SECRET" not in first
        assert "VISIBLE" in first
        assert "甲" not in first
        assert "1 / 2" in first.replace("\xa0", " ")
        assert "2 / 2" in second.replace("\xa0", " ")
        assert "\x00" not in first
        assert "\x00" not in second
        assert _red_rect(written[0]) == []
    finally:
        written.close()


def test_a_file_this_app_did_not_write_is_not_replaced(tmp_path, monkeypatch):
    _use_cjk_font(monkeypatch)
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    foreign = dest / "甲001 契約書.pdf"
    foreign.write_bytes(b"%PDF-foreign")
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001 契約書.pdf")
    result = write_jobs(tmp_path, (job,), last_written=())
    assert foreign.read_bytes() == b"%PDF-foreign"
    assert result["written"] == []
    assert result["errors"][0]["message"] == "同じ名前のファイルがあるため、書けませんでした。"
    assert result["keep"] == ()
    assert result["deleted"] == ()
    assert result["replaced"] == ()


def test_a_foreign_pdf_with_different_case_is_not_replaced(tmp_path):
    _require_font()
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    foreign = dest / "甲001 契約書.PDF"
    foreign.write_bytes(b"%PDF-foreign")
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001 契約書.pdf")
    result = write_jobs(tmp_path, (job,), last_written=())
    assert foreign.read_bytes() == b"%PDF-foreign"
    assert result["written"] == []
    assert not (dest / "甲001 契約書.pdf").exists() or (dest / "甲001 契約書.pdf").read_bytes() == b"%PDF-foreign"


def test_the_previous_app_file_is_replaced_and_named(tmp_path):
    _require_font()
    job = _job(tmp_path, "a.pdf", "甲第１号証", "甲001 契約書.pdf", "NEW")
    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    (dest / "甲001 契約書.pdf").write_bytes(b"%PDF-old")
    result = write_jobs(tmp_path, (job,), last_written=("甲001 契約書.pdf",))
    assert result["replaced"] == ("甲001 契約書.pdf",)
    assert (dest / "甲001 契約書.pdf").read_bytes() != b"%PDF-old"


def test_foreign_pdf_stays_and_the_card_uses_the_next_name(tmp_path):
    _require_font()
    from lexcrew_pdf.session import Session

    dest = tmp_path / "LexCrew-PDF-Downloads"
    dest.mkdir()
    numbered = dest / "甲001 契約書.pdf"
    numbered.write_bytes(b"%PDF-numbered")
    plain = dest / "契約書.pdf"
    plain.write_bytes(b"%PDF-plain")
    source = tmp_path / "a.pdf"
    _pdf(source, "BODY")
    session = Session(tmp_path)
    session.add_file(1, 0, str(source))
    session.set_title(1, "契約書", 0)
    assert session.view()["cards"][0]["slots"][0]["filename"] == "甲001 契約書 (2).pdf"
    preview = session.preview_generate()
    assert preview["replace"] == []
    assert preview["delete"] == []
    assert preview["keep"] == [{"existing": "甲001 契約書.pdf", "writing": "甲001 契約書 (2).pdf"}]
    result = session.generate()
    assert result["ok"] is True
    assert numbered.read_bytes() == b"%PDF-numbered"
    assert (dest / "甲001 契約書 (2).pdf").is_file()
    assert plain.read_bytes() == b"%PDF-plain"

    session.set_stamp_enabled(False)
    assert session.view()["cards"][0]["slots"][0]["filename"] == "契約書 (2).pdf"
    result = session.generate()
    assert result["ok"] is True
    assert plain.read_bytes() == b"%PDF-plain"
    assert (dest / "契約書 (2).pdf").is_file()
    assert not (dest / "甲001 契約書 (2).pdf").exists()


def test_generate_preview_names_replacement_and_deletion(tmp_path, monkeypatch):
    _use_cjk_font(monkeypatch)
    from lexcrew_pdf.session import Session

    source = tmp_path / "a.pdf"
    _pdf(source, "BODY")
    session = Session(tmp_path)
    session.add_file(1, 0, str(source))
    session.set_title(1, "契約書", 0)
    first = session.preview_generate()
    assert first["replace"] == []
    assert first["delete"] == []
    assert first["keep"] == []
    assert first["writing"] == ["甲001 契約書.pdf"]
    session.generate()
    session.set_title(1, "領収書", 0)
    preview = session.preview_generate()
    assert preview["replace"] == []
    assert preview["delete"] == ["甲001 契約書.pdf"]
    assert preview["keep"] == []
    result = session.generate()
    dest = tmp_path / "LexCrew-PDF-Downloads"
    assert not (dest / "甲001 契約書.pdf").exists()
    assert (dest / "甲001 領収書.pdf").is_file()
    assert "削除したファイル: 甲001 契約書.pdf" in result["message"]
    again = session.generate()
    assert "置き換えたファイル: 甲001 領収書.pdf" in again["message"]


def test_committing_the_filename_field_keeps_a_real_parenthesis(tmp_path):
    from lexcrew_pdf.session import Session

    source = tmp_path / "a.pdf"
    _pdf(source, "BODY")
    session = Session(tmp_path)
    session.add_file(1, 0, str(source))
    session.set_stamp_enabled(False)
    session.set_title(1, "覚書 (2)", 0)
    shown = session.view()["cards"][0]["slots"][0]["filename"]
    assert shown == "覚書 (2).pdf"
    session.set_title(1, shown, 0)
    assert session.layout.cards[0].slots[0].title == "覚書 (2)"
    session.set_title(1, "", 0)
    assert session.layout.cards[0].slots[0].title == ""
