# 정찰 폴백 레퍼런스

agent-browser 를 못 쓸 때만 읽는다. 티어 순서와 host 별 분기는 `SKILL.md` Step 2-0 에 있다.

## Windows 데몬

**Windows — 데몬은 분리해서 먼저 띄운다 (2026-10-23 실측).** 데몬이 없을 때의 첫 호출이 띄운 데몬은 호출자의 stdout/stderr 통로를 물려받아 쥔 채 산다. 그래서 출력 끝(EOF)을 기다리는 호출자 — PowerShell 파이프·`$x = (...)`·`Start-Job`·에이전트의 셸 도구 — 는 데몬이 죽을 때까지 돌아오지 않는다. CLI 는 몇 초 만에 끝나고 페이지도 열려 있으므로, **사이트 차단으로 오판하지 않는다**(쿠팡·다나와에서 두 번 이렇게 멈췄다 — 냉시동 60초+ / 데몬 있을 때 1.3초). 첫 호출 전에 `Start-Process agent-browser.cmd -ArgumentList 'open','about:blank' -WindowStyle Hidden -Wait` 로 데몬을 띄우면 이후 호출은 평소대로 2초 안팎이다. `close --all` 뒤에는 데몬이 사라지므로 다음 첫 호출 전에 다시 띄운다.

## Claude in Chrome 폴백 절차 (폴백 1)

agent-browser를 못 쓸 때 Claude 계열 host에서 쓴다. **사용자의 실제 Chrome**을 조종하므로 실제 쿠키·실제 IP가 그대로 붙는 것이 장점이다. 정찰 항목 5개는 그대로 대체된다.

| 정찰 항목 | 도구 |
|---|---|
| ① 스냅샷·DOM 구조 | `read_page` (a11y tree, `filter:"interactive"` / `depth` / `ref_id`로 축소) + `computer` 스크린샷 |
| ② 로딩 방식 판단 | `javascript_tool` — `#__next`/`#root`/`[data-reactroot]` 유무, 초기 DOM에 아이템이 있는지 |
| ③ CSS 셀렉터 | `javascript_tool` — 반복되는 `tag.class` 조합을 집계해 item_root 후보 도출 |
| ④ pagination | `javascript_tool` — `li.next a`/pager 텍스트/URL 패턴 |
| ⑤ 총 건수 | `javascript_tool` |

**네트워크 감시는 제약이 있다 (실측).** 아래 절차를 그대로 따르지 않으면 API를 못 찾는다.

1. **arming** — `read_network_requests`는 **처음 호출한 시점부터** 추적을 시작한다. 페이지를 연 직후 한 번 호출해 무장한다.
2. **navigate는 버퍼를 비운다** — 전체 리로드뿐 아니라 **SPA pushState 내비게이션에서도** 캡처가 초기화된다. 따라서 *페이지 로드 중에 나가는 XHR은 구조적으로 못 잡는다*.
3. **로드 후 액션으로 XHR을 재발생시킨다** — 스크롤(infinite scroll), 필터/정렬 변경, 다음 페이지 버튼 등 **내비게이션을 일으키지 않는** 상호작용을 준 뒤 `read_network_requests`를 읽는다.
4. **응답 본문은 안 나온다** — URL·method·statusCode만 반환한다. 위 "API 식별 2단계"의 2단계(JSON 필드 매칭)를 하려면, 후보 URL을 `javascript_tool`에서 페이지 컨텍스트로 재호출한다:
   ```js
   // 페이지 컨텍스트라 세션 쿠키·헤더가 그대로 탑승한다 (정찰용 1회 호출)
   await fetch('<후보 API URL>', {cache:'no-store'}).then(r => r.json())
   ```
   `fetch`·`XMLHttpRequest` 둘 다 캡처 대상임은 확인됐다. 광고·분석 픽셀(criteo/adnxs/facebook)과 RUM(Datadog `browser-intake-datadoghq.com/api/v2/rum`)이 진짜 API보다 훨씬 많으므로, `urlPattern`을 `/api/`가 아니라 **1st-party 도메인**으로 걸어 읽는다.

**값 마스킹에 주의한다 (실측).** Claude in Chrome은 자격증명처럼 보이는 값을 자동으로 가린다 — `[BLOCKED: JWT token]`, `[BLOCKED: Cookie/query string data]`, `[BLOCKED: Base64 encoded data]`. 원시 덩어리를 통째로 뽑으면 정작 필요한 부분이 가려진다:

- ❌ `el.outerHTML` 통째 덤프, `JSON.parse(...)` 결과 전체 반환, 쿼리스트링 포함 URL 그대로 반환
- ✅ **속성·키 이름 단위로 뽑는다** — `Object.keys(obj)`, `el.className`, `el.getAttribute('href')`, `locator.count()`
- 응답 구조를 볼 때도 값이 아니라 키만: `Object.keys(j)`, `Object.keys(j.data[0])`

즉 마스킹은 정찰을 막지 않는다. 정찰에 필요한 건 값이 아니라 **구조**이므로, 처음부터 키·개수·셀렉터만 뽑으면 걸리지 않는다.

> **여기서도 수집은 금지다.** `javascript_tool`은 구조 파악과 API 후보 1회 검증에만 쓴다. 페이지 안에서 루프 돌려 전량 추출하는 것은 절대 규칙 2 위반 — 수집은 `crawl_script.py`로 한다.
>
> **원격 전용 환경(Cowork)에서는 정찰까지만 가능하다.** 샌드박스 egress가 기본 "package managers only"라 대상 사이트 직접 접속이 막히고, 통과시켜도 데이터센터 IP라 안티봇 프로필이 재현되지 않으며, VM에서 호스트 Chrome의 CDP 포트(9222)에 붙을 수 없어 Akamai 대응이 불가능하다. 원격에서는 정찰 → profile.json 갱신까지 하고, 수집은 로컬에서 이어서 실행한다.

## ChatGPT Chrome Browser Use 폴백 절차 (Codex 폴백 1)

agent-browser를 못 쓰고 현재 Codex 세션에 `chrome:control-chrome` 스킬이 있으며 사용자의 ChatGPT Chrome 확장이 연결돼 있을 때만 쓴다. 스킬을 먼저 읽고 그 Bootstrap·Chrome 선택 절차를 그대로 따른다. 반드시 `agent.browsers.get("chrome")`으로 **Chrome을 명시 선택**하고, 연결 후 `chrome.nameSession(...)`을 호출한 다음 탭을 생성하거나 사용자가 지정한 탭을 claim한다. 다른 브라우저 surface로 자동 대체하지 않는다.

이 경로는 **사용자의 실제 Chrome**을 조종하므로 기존 브라우저 상태·로그인 세션·실제 IP가 적용되는 것이 장점이다. 단 브라우저 쿠키·localStorage·프로필·비밀번호를 직접 조회하지 않는다.

| 정찰 항목 | Browser Use API |
|---|---|
| ① 스냅샷·DOM 구조 | `tab.playwright.domSnapshot()` + 필요 시 `tab.screenshot()` |
| ② 로딩 방식 판단 | `tab.playwright.evaluate()`의 read-only page scope에서 `#__next`/`#root`/`[data-reactroot]`·초기 아이템 유무 확인 |
| ③ CSS 셀렉터 | `tab.playwright.locator()`의 `count()` 또는 read-only `evaluate()`로 반복되는 `tag.class` 조합과 매칭 개수만 집계 |
| ④ pagination | `locator()`/`evaluate()`로 next/pager URL·텍스트 확인 후 `expectNavigation()` + `click()`으로 1회 검증 |
| ⑤ 총 건수 | read-only `evaluate()`로 표시 총계 또는 `총 페이지 × 페이지당 건수` 확인 |

**네트워크 감시는 제한적이다 (실측).**

1. `tab.capabilities.list()`에 `pageAssets`가 있으면 해당 capability의 `documentation()`을 먼저 읽고 `pageAssets.list()`로 현재 페이지에서 관찰된 script/image/stylesheet/font URL을 확인한다.
2. Browser Use 공개 API는 일반 document/XHR/fetch 요청 목록과 응답 status/header/body 캡처를 제공하지 않는다. read-only `evaluate()` scope에서도 `window.performance`/`document.defaultView.performance`를 사용할 수 없었다.
3. 따라서 `/api/`·`/graphql/`·`/v1/` 후보나 JSON 응답 필드 매핑이 필요한 사이트는 **네트워크 감시 부분에 한해** 폴백 2의 Playwright `sync_api`(`page.on("response")`)를 병행한다. profile.json `notes`에는 `Codex 폴백 1 Chrome Browser Use + 폴백 2 network 보조`처럼 둘 다 기록한다.

> **여기서도 수집은 금지다.** Browser Use의 `evaluate()`/locator는 구조·셀렉터·페이지네이션·건수 판정에만 쓴다. DOM을 루프로 전량 추출하지 않는다. 수집은 반드시 `crawl_script.py` 안의 Scrapling 또는 Playwright로 한다.
