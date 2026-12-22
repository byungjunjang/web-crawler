"""scripts/export_excel.py — 수집 데이터를 엑셀 파일로 출력하고 완료 여부를 판정"""
import os
import re
import sys
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from utils import detect_pii, validate_values

MIN_COUNT_RATIO = 0.9     # SKILL.md 「검증 통과 기준」
MAX_EMPTY_RATIO = 0.1

# 숫자처럼 생겼지만 계산할 값이 아닌 컬럼 — 글자로 둔다.
_TEXT_HEADER = re.compile(r"번호|코드|전화|연락처|우편|일자|날짜|isbn|sku|code|(?<![a-z])id$", re.I)
_NUMBER = re.compile(r"₩?\s*(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*원?")
_DATE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})\.?(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?")


class CrawlIncomplete(Exception):
    """엑셀은 저장했지만 수집이 끝났다고 볼 수 없다. 이 예외를 잡아서 '완료' 로 보고하지 않는다."""


def _say(text: str):
    """Windows 에서 출력을 파이프로 받으면 cp949 라서 '—' 하나에 print 가 죽는다."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "replace").decode(encoding))


def _to_number(text: str):
    match = _NUMBER.fullmatch(text)
    if not match:
        return None
    digits = match.group(1).replace(",", "")
    # 앞자리 0 은 식별자이고, 15자리를 넘으면 엑셀이 뒷자리를 0 으로 바꾼다.
    if re.match(r"-?0\d", digits) or len(re.sub(r"\D", "", digits)) > 15:
        return None
    return float(digits) if "." in digits else int(digits)


def _to_date(text: str):
    match = _DATE.fullmatch(text)
    try:
        return datetime(*(int(g or 0) for g in match.groups())) if match else None
    except ValueError:
        return None


def _typed_column(header: str, values: list) -> tuple[list, str | None]:
    """(엑셀에 쓸 값, 표시 형식). 글자 값이 전부 같은 형식일 때만 바꾼다."""
    texts = [v.strip() for v in values if isinstance(v, str) and v.strip()]
    is_text_header = bool(_TEXT_HEADER.search(str(header)))
    number_format = None

    for convert in (None if is_text_header else _to_number, _to_date):
        if not convert or not texts:
            continue
        parsed = {t: convert(t) for t in set(texts)}
        if all(v is not None for v in parsed.values()):
            values = [(parsed[v.strip()] if v.strip() else None) if isinstance(v, str) else v
                      for v in values]
            if convert is _to_date:
                has_time = any(":" in t for t in texts)
                number_format = "yyyy-mm-dd hh:mm" if has_time else "yyyy-mm-dd"
            break

    # 만 단위부터 천 단위 구분 쉼표를 붙인다 — 연도(2026)에는 붙지 않는다.
    numbers = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if (not is_text_header and numbers and all(isinstance(v, int) for v in numbers)
            and max(map(abs, numbers)) >= 10000):
        number_format = "#,##0"
    return values, number_format


def check_crawl(data: list[dict], *, expected: int | None = None,
                page_size: int | None = None, last_page_count: int | None = None,
                schema: dict | None = None) -> tuple[list[str], list[str]]:
    """(완료로 볼 수 없는 이유, 막지는 않고 알리기만 할 점).

    schema 에 적은 규칙은 어기면 막는다. 안 적은 컬럼은 전부 비었을 때만 막는다 — 일부 빈값과
    '전부 같은 값' 은 정상인 경우가 많아(쇼핑몰명·월세), 막으면 이 검사 자체를 무시하게 된다.
    """
    schema = schema or {}
    problems = []
    if expected is not None:
        if len(data) < expected * MIN_COUNT_RATIO:
            problems.append(f"건수 부족: 사이트 표시 {expected}건 중 {len(data)}건만 수집")
    elif page_size is not None and last_page_count is not None:
        if last_page_count >= page_size:
            problems.append(
                f"마지막으로 받은 페이지가 가득 찼습니다({last_page_count}/{page_size}건) — 다음 페이지가 남아 있습니다")
    else:
        problems.append(
            "다 받았다는 근거가 없습니다 — expected=(사이트가 표시한 총 건수) 또는 "
            "page_size=, last_page_count= 를 넘기세요")
    problems += validate_values(data, schema)

    undeclared = [c for c in dict.fromkeys(key for row in data for key in row) if c not in schema]
    empty = [c for c in undeclared if all(row.get(c) in (None, "") for row in data)]
    problems += [f"필드 '{c}' 가 전부 비어 있습니다" for c in empty]
    notes = validate_values(data, {c: {"max_empty_ratio": MAX_EMPTY_RATIO}
                                   for c in undeclared if c not in empty})
    return problems, notes


def export_to_excel(data: list[dict], filepath: str, sheet_name: str = "수집 데이터", *,
                    expected: int | None = None, page_size: int | None = None,
                    last_page_count: int | None = None, schema: dict | None = None) -> str | None:
    """데이터 리스트를 엑셀 파일로 저장하고 완료 여부를 판정.

    Args:
        data: 딕셔너리 리스트. 각 딕셔너리의 키가 헤더가 됨.
        filepath: 저장할 .xlsx 파일 경로.
        sheet_name: 시트 이름 (기본값: "수집 데이터").
        expected: 사이트가 표시한 총 건수.
        page_size, last_page_count: 총 건수를 모를 때. 마지막 페이지가 page_size 보다 적으면 끝까지 받은 것이다.
        schema: validate_values 규칙. 안 적은 컬럼은 전부 비었을 때만 막고, 나머지는 알리기만 한다.

    Returns:
        저장된 파일 경로. 데이터가 없으면 None.

    Raises:
        CrawlIncomplete: 파일은 저장했지만 검사에 걸렸을 때. 키워드 인자를 하나도 안 넘기면
            예외 대신 [완료 미확인] 을 출력한다 (인자가 생기기 전에 쓴 스크립트).
    """
    if not data:
        return None

    os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name
    headers = list(dict.fromkeys(key for item in data for key in item))

    bold_font = Font(bold=True)
    for col_idx, header in enumerate(headers, 1):
        ws.cell(row=1, column=col_idx, value=header).font = bold_font
        originals = [item.get(header) for item in data]
        values, number_format = _typed_column(header, originals)
        for row_idx, value in enumerate(values, 2):
            cell = ws.cell(row=row_idx, column=col_idx, value=value)
            if number_format and value is not None and not isinstance(value, str):
                cell.number_format = number_format
        max_len = max(len(str(v)) for v in [header, *originals] if v is not None)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 2, 50)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(data) + 1}"

    wb.save(filepath)

    problems, notes = check_crawl(data, expected=expected, page_size=page_size,
                                  last_page_count=last_page_count, schema=schema)
    for note in [*(f"[개인정보] {w}" for w in detect_pii(data)), *notes]:
        _say(f"[확인 필요] {note}")
    if problems and expected is page_size is last_page_count is schema is None:
        # 예전 스크립트는 저장 뒤에도 할 일이 남아 있다 (브라우저 종료, 프로필 저장)
        _say(f"[완료 미확인] {len(data)}건 → {filepath}\n- " + "\n- ".join(problems))
        return filepath
    if problems:
        raise CrawlIncomplete(
            f"{filepath} 에 {len(data)}건을 저장했지만 완료가 아닙니다:\n- " + "\n- ".join(problems)
            + "\n값이 정상이면 schema 에 그 필드의 규칙을 적고 저장만 다시 하세요(재수집 불필요)")
    _say(f"[검사 통과] {len(data)}건 → {filepath}")
    return filepath
