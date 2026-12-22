# 로그인 후 수집 레퍼런스

로그인이 필요한 사이트에서 아래 순서를 따른다.

0. **먼저 `agent-browser close --all`.** 정찰로 이미 데몬이 떠 있으면 이후 호출의
   `--headed`·`--profile`·`--session` 이 **경고 한 줄만 남기고 무시된다**
   (`⚠ --profile ignored: daemon already running`). 창이 안 뜬 채로 "로그인해 주세요" 라고
   말하게 되는 실패가 여기서 나온다.
1. 전용 프로필로 **보이는 창**을 띄운다 — `agent-browser --headed --profile <경로> open <로그인URL>`.
   사용자의 평소 Chrome 프로필을 붙이지 않는다(다른 사이트 세션까지 딸려온다).
   경로를 주면 로그인이 그 디렉터리에 남아 다음 호출에서도 유지된다.
2. 사용자에게 안내하고 **직접 로그인하도록 기다린다.** ID/PW 를 대신 입력하지 않고,
   코드·파일·메모리 어디에도 저장하지 않는다. CAPTCHA·2단계 인증도 사용자가 처리한다.
3. 로그인 여부를 **쿠키 이름으로 확인한다** — 값은 출력하지 않는다.
   (예: 네이버 `NID_AUT`/`NID_SES`, 인스타그램 `sessionid`/`ds_user_id`)
4. `agent-browser state save <스크래치경로>` 로 받은 뒤 **대상 도메인분만 골라**
   `output/<도메인>/cookies.json` 에 넣는다 — 프로필 전체 쿠키를 프로젝트 폴더로 옮기지 않는다.
5. 수집 시 주입은 **요청별 인자**로 한다: `session.get(url, cookies=jar)`.
   `session.cookies.update(jar)` 는 동작하지 않는다(`_SyncSessionLogic` 에 `.cookies` 없음).

### 쿠키 전달 흐름 (로그인 후)

```python
import json
from utils import plain_session

# 1. agent-browser로 수동 로그인 후 쿠키 추출 → output/<도메인>/cookies.json 저장
#    ★ 수동 로그인 전에 `agent-browser close --all` — 데몬이 떠 있으면 --headed 가 무시된다
with open("output/<도메인>/cookies.json") as f:
    cookies = json.load(f)   # {"name": "value", ...}

# 2. 사다리 2단 세션에 주입 (위장 인자 없음 — 로그인 쿠키는 위장이 아니다)
#    ★ 쿠키는 **요청별 인자**로 넘긴다. `session.cookies.update(...)` 는 동작하지 않는다 —
#      plain_session() 이 돌려주는 _SyncSessionLogic 에는 .cookies 속성이 없다.
with plain_session() as session:
    resp = session.get(url, cookies=cookies)
```

쿠키 파일은 `.gitignore`의 `**/cookies*.json` 패턴으로 자동 차단된다. 전용 프로필 창에서
받은 상태를 저장했다면 **대상 도메인분만 골라** 넣는다 — 다른 사이트 세션까지 프로젝트
폴더로 들어오지 않게.
