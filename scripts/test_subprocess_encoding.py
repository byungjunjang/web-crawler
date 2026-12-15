"""하위 명령 출력 디코딩 회귀 검사 (#18 과 같은 패턴). 외부 요청은 하지 않는다.

한국어 Windows(cp949 로캘)에서 UTF-8 출력을 로캘 인코딩으로 읽으면
리더 스레드가 UnicodeDecodeError 로 죽고 stdout 이 None 이 된다.
"""
from types import SimpleNamespace

import chrome_cdp
import preflight


def test_preflight_run_decodes_utf8_regardless_of_locale(monkeypatch):
    raw = "agent-browser 한글사용자\n".encode("utf-8")

    def run(cmd, *args, **kwargs):
        try:
            stdout = raw.decode(kwargs.get("encoding", "cp949"),
                                errors=kwargs.get("errors", "strict"))
        except UnicodeDecodeError:
            stdout = None  # 디코딩 실패 시 실제 subprocess 가 돌려주는 값
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(preflight.subprocess, "run", run)
    r = preflight._run(["agent-browser", "--version"])
    assert r.stdout == "agent-browser 한글사용자\n"


def test_check_existing_chrome_stdout_none_returns_empty(monkeypatch):
    monkeypatch.setattr(chrome_cdp.subprocess, "run",
                        lambda *a, **kw: SimpleNamespace(returncode=0, stdout=None, stderr=None))
    assert chrome_cdp.check_existing_chrome() == []
