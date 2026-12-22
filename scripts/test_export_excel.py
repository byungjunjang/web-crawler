"""scripts/test_export_excel.py"""
import io
import os
from datetime import datetime

import pytest
from openpyxl import load_workbook
from export_excel import CrawlIncomplete, export_to_excel


def test_export_creates_file(tmp_path):
    data = [
        {"상품명": "테스트 상품 A", "가격": 15000, "리뷰수": 42},
        {"상품명": "테스트 상품 B", "가격": 23000, "리뷰수": 17},
    ]
    filepath = str(tmp_path / "test_output.xlsx")
    result = export_to_excel(data, filepath, expected=len(data))
    assert os.path.exists(result)


def test_export_correct_content(tmp_path):
    data = [
        {"상품명": "상품A", "가격": 10000},
        {"상품명": "상품B", "가격": 20000},
    ]
    filepath = str(tmp_path / "test.xlsx")
    export_to_excel(data, filepath, expected=len(data))
    wb = load_workbook(filepath)
    ws = wb.active
    # Header
    assert ws.cell(1, 1).value == "상품명"
    assert ws.cell(1, 2).value == "가격"
    # Data
    assert ws.cell(2, 1).value == "상품A"
    assert ws.cell(2, 2).value == 10000
    assert ws.cell(3, 1).value == "상품B"
    assert ws.max_row == 3  # header + 2 rows


def test_export_header_bold(tmp_path):
    data = [{"col1": "val"}]
    filepath = str(tmp_path / "test.xlsx")
    export_to_excel(data, filepath, expected=len(data))
    wb = load_workbook(filepath)
    ws = wb.active
    assert ws.cell(1, 1).font.bold is True


def test_export_auto_filter(tmp_path):
    data = [{"a": 1, "b": 2}]
    filepath = str(tmp_path / "test.xlsx")
    export_to_excel(data, filepath, expected=len(data))
    wb = load_workbook(filepath)
    ws = wb.active
    assert ws.auto_filter.ref is not None


def test_export_empty_data(tmp_path):
    filepath = str(tmp_path / "empty.xlsx")
    result = export_to_excel([], filepath)
    assert result is None  # No file created for empty data


def test_export_korean_encoding(tmp_path):
    data = [{"이름": "홍길동", "주소": "서울시 강남구"}]
    filepath = str(tmp_path / "korean.xlsx")
    export_to_excel(data, filepath, expected=len(data))
    wb = load_workbook(filepath)
    ws = wb.active
    assert ws.cell(2, 1).value == "홍길동"


def _columns(rows, tmp_path, **kw):
    """저장한 엑셀을 다시 읽어 {헤더: [셀, ...]} 로 돌려준다."""
    path = str(tmp_path / "typed.xlsx")
    export_to_excel(rows, path, expected=len(rows), **kw)
    ws = load_workbook(path).active
    assert ws.freeze_panes == "A2"
    return {col[0].value: list(col[1:]) for col in ws.iter_cols()}


def test_text_numbers_become_numbers(tmp_path):
    cols = _columns([{"추정가격": "217,680,000", "보상금": "1,000,000원", "별점": "4.5"},
                     {"추정가격": "0", "보상금": "500원", "별점": "5"}], tmp_path)
    assert [c.value for c in cols["추정가격"]] == [217680000, 0]
    assert cols["추정가격"][0].number_format == "#,##0"
    assert [c.value for c in cols["보상금"]] == [1000000, 500]
    assert [c.value for c in cols["별점"]] == [4.5, 5]


def test_blank_in_number_column_becomes_empty_cell(tmp_path):
    cols = _columns([{"제목": "a", "가격": "15,000"}, {"제목": "b", "가격": ""}], tmp_path)
    assert [c.value for c in cols["가격"]] == [15000, None]


def test_identifiers_and_mixed_text_stay_text(tmp_path):
    row = {"상품번호": "1000000001", "리뷰ID": "200000002", "확인일자": "20260101",
           "규격": "100", "식별": "0012", "긴수": "1234567890123456", "공고번호": "R26BK01864148-000"}
    cols = _columns([row, {**row, "규격": "100x200"}], tmp_path)
    assert {h: c[0].value for h, c in cols.items()} == row


def test_year_gets_no_thousands_separator(tmp_path):
    cols = _columns([{"연도": "2026"}], tmp_path)
    assert cols["연도"][0].value == 2026
    assert cols["연도"][0].number_format == "General"


def test_text_dates_become_dates(tmp_path):
    cols = _columns([{"게시일시": "2026/05/13 10:22", "작성일": "2015.02.28.", "비고": "2026-02-30"}], tmp_path)
    assert cols["게시일시"][0].value == datetime(2026, 5, 13, 10, 22)
    assert cols["게시일시"][0].number_format == "yyyy-mm-dd hh:mm"
    assert cols["작성일"][0].value == datetime(2015, 2, 28)
    assert cols["비고"][0].value == "2026-02-30"      # 없는 날짜는 건드리지 않는다


@pytest.mark.parametrize("evidence,reason", [
    ({"schema": {}}, "근거가 없습니다"),
    ({"expected": 364}, "건수 부족"),
    ({"page_size": 100, "last_page_count": 100}, "다음 페이지가 남아"),   # 나라장터 200/364건 사고
])
def test_incomplete_crawl_is_saved_but_not_reported_as_done(tmp_path, evidence, reason):
    path = str(tmp_path / "partial.xlsx")
    with pytest.raises(CrawlIncomplete, match=reason):
        export_to_excel([{"n": i} for i in range(200)], path, **evidence)
    assert load_workbook(path).active.max_row == 201


def test_call_without_evidence_keeps_old_scripts_running(tmp_path, capsys):
    path = str(tmp_path / "old.xlsx")
    assert export_to_excel([{"n": i, "빈칸": ""} for i in range(200)], path) == path
    out = capsys.readouterr().out
    assert "[완료 미확인]" in out and "[검사 통과]" not in out


def test_messages_survive_a_cp949_pipe(tmp_path, monkeypatch):
    pipe = io.TextIOWrapper(io.BytesIO(), encoding="cp949")
    monkeypatch.setattr("sys.stdout", pipe)
    assert export_to_excel([{"메일": "a@example.com", "n": i} for i in range(3)], str(tmp_path / "win.xlsx"), expected=3)


def test_short_last_page_proves_completeness(tmp_path):
    path = str(tmp_path / "done.xlsx")
    assert export_to_excel([{"n": i} for i in range(364)], path, page_size=100, last_page_count=64) == path


def test_fully_empty_column_blocks_but_partial_and_uniform_only_notify(tmp_path, capsys):
    rows = [{"쇼핑몰": "A몰", "월세": "" if i < 5 else i} for i in range(20)]
    assert export_to_excel(rows, str(tmp_path / "ok.xlsx"), expected=20)
    out = capsys.readouterr().out
    assert "[확인 필요] 필드 '월세' 빈값 비율 5/20" in out
    assert "[확인 필요] 필드 '쇼핑몰' 중복률 100%" in out

    with pytest.raises(CrawlIncomplete, match="'평점' 가 전부 비어"):
        export_to_excel([{**r, "평점": ""} for r in rows], str(tmp_path / "bad.xlsx"), expected=20)
    assert export_to_excel([{**r, "평점": ""} for r in rows], str(tmp_path / "ok2.xlsx"), expected=20,
                           schema={"평점": {}})      # 비어도 되는 필드라고 적으면 통과


def test_declared_rule_blocks(tmp_path):
    rows = [{"월세": "" if i < 5 else i} for i in range(20)]
    with pytest.raises(CrawlIncomplete, match="빈값 비율 5/20"):
        export_to_excel(rows, str(tmp_path / "x.xlsx"), expected=20, schema={"월세": {"max_empty_ratio": 0.1}})


def test_schema_field_missing_from_data_is_reported(tmp_path):
    with pytest.raises(CrawlIncomplete, match="필수 필드 '가격'"):
        export_to_excel([{"제목": "a"}], str(tmp_path / "x.xlsx"), expected=1,
                        schema={"가격": {"required": True}})


def test_personal_data_is_announced_but_does_not_block(tmp_path, capsys):
    assert export_to_excel([{"문의": "a@example.com"}], str(tmp_path / "pii.xlsx"), expected=1)
    assert "[확인 필요] [개인정보] 이메일" in capsys.readouterr().out
