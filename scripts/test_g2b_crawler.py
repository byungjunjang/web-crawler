"""crawlers/g2b_go_kr.py — 네트워크 없이 페이지 넘김과 값 정리를 검사한다."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crawlers"))
import g2b_go_kr as g2b
from export_excel import CrawlIncomplete

DAY = date(2026, 12, 22)


def _site(total: int, name="승강기 교체공사"):
    """공고 total 건을 가진 가짜 목록 API. 실제 API 처럼 총 건수를 알려 주지 않는다."""
    calls = []

    def search(cond):
        calls.append(cond)
        last = min(cond["endIndex"], total)
        return [{"bidPbancUntyNoOrd": f"R{i}", "bidPbancNm": name} for i in range(cond["startIndex"], last + 1)]
    return search, calls


@pytest.mark.parametrize("total,pages", [(0, 1), (8, 1), (100, 2), (200, 3), (364, 4)])
def test_pages_until_short_page(total, pages):
    """2026-12-22: 총 건수(totCnt)를 믿던 스크립트가 364건 중 200건만 받고 완료로 보고했다."""
    search, calls = _site(total)
    rows, last = g2b.collect(search, ["승강기"], DAY, DAY)
    assert (len(rows), len(calls)) == (total, pages)
    assert last < g2b.PAGE_SIZE


def test_long_period_is_split_without_gap_or_overlap():
    spans = list(g2b.windows(date(2026, 10, 1), date(2026, 12, 5)))
    assert spans == [("20261001", "20261030"), ("20261031", "20261129"), ("20261130", "20261205")]


def test_duplicates_across_keywords_are_merged():
    search, _ = _site(5, name="교량터널 정비")
    assert len(g2b.collect(search, ["교량", "터널"], DAY, DAY)[0]) == 5


def test_unfiltered_result_is_rejected():
    """키워드가 안 먹으면 전체 공고 수만 건이 온다 — 조용히 받지 않는다."""
    search, _ = _site(5, name="도로 포장공사")
    with pytest.raises(CrawlIncomplete, match="적용되지 않았습니다"):
        g2b.collect(search, ["승강기"], DAY, DAY)


@pytest.mark.parametrize("keyword,name", [("유지보수", "승강기 유지 보수"), ("cctv", "CCTV 설치")])
def test_spacing_and_case_do_not_matter(keyword, name):
    search, _ = _site(1, name=name)
    assert g2b.collect(search, [keyword], DAY, DAY)[0]


def test_row_values_are_cleaned():
    row = g2b.to_row({"bidPbancNm": " 승강기&#40;2호&#41; ", "prspPrce": 18090909, "alotBgtAmt": None,
                      "pbancPstgDt": "2026/12/15 15:24&lt;br/&gt;&#40;2026/12/16 12:00&#41;"})
    assert row["공고명"] == "승강기(2호)"
    assert (row["게시일시"], row["마감일시"]) == ("2026/12/15 15:24", "2026/12/16 12:00")
    assert (row["추정가격"], row["배정예산"]) == (18090909, None)
