"""나라장터(g2b.go.kr) 입찰공고 검색 — 고정 스크립트. 복사하지 말고 인자만 바꿔 실행한다.

사용:
    python crawlers/g2b_go_kr.py 승강기                                  # 최근 30일
    python crawlers/g2b_go_kr.py 교량 터널 --type 기술용역                # 여러 키워드, 업무구분
    python crawlers/g2b_go_kr.py 승강기 --from 2026-01-01 --to 2026-06-30

브라우저로 세션을 연 뒤, 화면이 보낸 첫 검색 요청의 헤더를 그대로 써서 목록 API 를 부른다.
"""
import argparse
import html
import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from export_excel import CrawlIncomplete, export_to_excel
from utils import sanitize_filename

API = "https://www.g2b.go.kr/pn/pnp/pnpe/BidPbac/selectBidPbacScrollTypeList.do"
SEARCH_BUTTON = "#mf_wfm_container_tacBidPbancLst_contents_tab2_body_btnS0004"
MENU = "입찰공고목록"
PAGE_SIZE = 100
WINDOW_DAYS = 30      # 화면 기본 조회기간. 더 긴 기간은 나눠서 부른다
SCHEMA = {
    "공고번호": {"type": "str", "required": True},
    "공고명": {"type": "str", "required": True},
    "게시일시": {"type": "str", "required": True},
    "업무구분": {"allow_uniform": True},
    # 민간·조합 공고는 금액을 비워 두는 일이 많다
    "추정가격": {"type": "int", "min": 0},
    "배정예산": {"type": "int", "min": 0},
}


def clean(value) -> str:
    text = re.sub(r"<[^>]+>", " ", html.unescape(str(value or "")))
    return re.sub(r"\s+", " ", text).strip()


def squash(text: str) -> str:
    """검색은 공백과 대소문자를 구분하지 않는다."""
    return re.sub(r"\s", "", text).casefold()


def to_row(item: dict) -> dict:
    posted, closing = (re.findall(r"\d{4}/\d\d/\d\d \d\d:\d\d", clean(item.get("pbancPstgDt"))) + ["", ""])[:2]
    price = lambda key: None if item.get(key) in (None, "") else int(item[key])
    return {
        "공고번호": clean(item.get("bidPbancUntyNoOrd")),
        "업무구분": clean(item.get("prcmBsneSeCdNm")),
        "공고명": clean(item.get("bidPbancNm")),
        "발주기관": clean(item.get("oderInstUntyGrpNm")),
        "수요기관": clean(item.get("dmstNm")),
        "게시일시": posted,
        "마감일시": closing,
        "추정가격": price("prspPrce"),
        "배정예산": price("alotBgtAmt"),
        "낙찰방법": clean(item.get("scsbdMthdNm")),
        "공고상태": clean(item.get("pbancSttsNm")),
    }


def windows(start: date, end: date):
    while start <= end:
        stop = min(start + timedelta(days=WINDOW_DAYS - 1), end)
        yield start.strftime("%Y%m%d"), stop.strftime("%Y%m%d")
        start = stop + timedelta(days=1)


def collect(search, keywords: list[str], start: date, end: date) -> tuple[list[dict], int]:
    """(중복 없는 행, 마지막 페이지들의 최대 건수). search(조건 dict) 는 result 목록을 돌려준다.

    응답에 총 건수가 없다. 그래서 페이지가 PAGE_SIZE 보다 적게 올 때까지 받는다.
    """
    rows, last_page_count = {}, 0
    for keyword in keywords:
        for begin, stop in windows(start, end):
            index = 1
            while True:
                items = search({"bidPbancNm": keyword, "fromBidDt": begin, "toBidDt": stop,
                                "startIndex": index, "endIndex": index + PAGE_SIZE - 1})
                page_rows = [to_row(item) for item in items]
                # 키워드가 안 먹으면 전체 공고 수만 건이 온다
                hits = sum(squash(keyword) in squash(row["공고명"]) for row in page_rows)
                if hits < len(page_rows) / 2:
                    raise CrawlIncomplete(
                        f"'{keyword}' 검색 결과 {len(page_rows)}건 중 {hits}건만 키워드가 들어 있습니다 — 검색 조건이 적용되지 않았습니다")
                rows.update((row["공고번호"], row) for row in page_rows)
                index += PAGE_SIZE
                if len(items) < PAGE_SIZE:
                    break
            last_page_count = max(last_page_count, len(items))
            print(f"{keyword} {begin}~{stop}: 누적 {len(rows)}건", flush=True)
    return list(rows.values()), last_page_count


def open_search(page):
    """세션을 열고 search 함수를 돌려준다."""
    page.goto("https://www.g2b.go.kr/", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_function(
        "t => [...document.querySelectorAll('a')].some(e => e.textContent.trim() === t)", arg=MENU, timeout=60000)
    page.wait_for_load_state("networkidle")
    # 공지 팝업이 마우스 클릭을 가로채므로 스크립트로 누른다
    page.evaluate("t => [...document.querySelectorAll('a')].find(e => e.textContent.trim() === t).click()", MENU)
    page.wait_for_selector(SEARCH_BUTTON, state="attached", timeout=60000)
    page.wait_for_load_state("networkidle")
    with page.expect_request(API, timeout=60000) as first:
        page.evaluate("s => document.querySelector(s).click()", SEARCH_BUTTON)
    body = first.value.post_data_json
    headers = {k: v for k, v in first.value.headers.items()
               if k in ("content-type", "accept", "submissionid", "menu-info", "target-id", "usr-id")}

    def search(conditions: dict) -> list[dict]:
        body["dlBidPbancLstM"].update(conditions)
        page.wait_for_timeout(300)
        data = page.evaluate(
            """async ([url, headers, body]) => {
                const res = await fetch(url, {method: 'POST', headers, body});
                if (!res.ok) throw new Error('목록 API HTTP ' + res.status);
                return res.json();
            }""", [API, headers, json.dumps(body)])
        return data["result"]

    return search


def main():
    ap = argparse.ArgumentParser(description="나라장터 입찰공고 검색")
    ap.add_argument("keywords", nargs="+", metavar="키워드")
    ap.add_argument("--from", dest="start", type=date.fromisoformat, help="YYYY-MM-DD (기본: 종료일 포함 30일 전)")
    ap.add_argument("--to", dest="end", type=date.fromisoformat, default=date.today(), help="YYYY-MM-DD (기본: 오늘)")
    ap.add_argument("--type", dest="kind", help="업무구분 이름의 일부 (예: 기술용역, 공사, 물품)")
    args = ap.parse_args()
    start = args.start or args.end - timedelta(days=WINDOW_DAYS - 1)
    if start > args.end:
        ap.error("--from 이 --to 보다 늦습니다")

    began = time.time()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        rows, last_page_count = collect(open_search(browser.new_page(locale="ko-KR")), args.keywords, start, args.end)
        browser.close()

    found = len(rows)
    if args.kind:
        kinds = sorted({r["업무구분"] for r in rows})
        rows = [r for r in rows if args.kind in r["업무구분"]]
        print(f"업무구분 '{args.kind}': {found}건 중 {len(rows)}건 (있는 업무구분: {', '.join(kinds)})")
    if not rows:
        raise SystemExit("조건에 맞는 공고가 0건입니다")

    out = ROOT / "output/g2b.go.kr" / (
        sanitize_filename("_".join([*args.keywords, args.kind or "", "입찰공고"]).replace("__", "_"))
        + datetime.now().strftime("_%Y%m%d_%H%M%S"))
    out.mkdir(parents=True)
    (out / "raw_data.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    export_to_excel(rows, str(out / "crawl_result.xlsx"), "입찰공고",
                    page_size=PAGE_SIZE, last_page_count=last_page_count, schema=SCHEMA)
    print(f"완료 {len(rows)}건, {time.time() - began:.1f}초")


if __name__ == "__main__":
    main()
