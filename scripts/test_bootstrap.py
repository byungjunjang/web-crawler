"""bootstrap.py 브라우저 준비 판정 회귀 검사. 외부 요청·다운로드는 하지 않는다."""
from types import SimpleNamespace

import bootstrap


def _dry_run(root):
    return (
        "Chrome for Testing 148 (playwright chromium v1223)\n"
        f"  Install location:    {root / 'chromium-1223'}\n"
        "  Download url:        https://example.invalid/a.zip\n\n"
        "Chrome Headless Shell 148 (playwright chromium-headless-shell v1223)\n"
        f"  Install location:    {root / 'chromium_headless_shell-1223'}\n"
    )


def _fake_run(root, calls=None):
    def run(cmd, *args, **kwargs):
        if calls is not None:
            calls.append(list(cmd))
        return SimpleNamespace(returncode=0, stdout=_dry_run(root), stderr="")
    return run


def _complete(path):
    path.mkdir(parents=True)
    (path / "INSTALLATION_COMPLETE").touch()


def test_old_chromium_build_is_not_ready(tmp_path, monkeypatch):
    # 옛 빌드만 있고 현재 playwright 가 쓰는 빌드는 없다 — 예전 판정은 True 였다.
    _complete(tmp_path / "chromium-1208")
    monkeypatch.setattr(bootstrap.subprocess, "run", _fake_run(tmp_path))
    assert bootstrap.browsers_ready() is False


def test_required_builds_present_is_ready(tmp_path, monkeypatch):
    _complete(tmp_path / "chromium-1223")
    _complete(tmp_path / "chromium_headless_shell-1223")
    monkeypatch.setattr(bootstrap.subprocess, "run", _fake_run(tmp_path))
    assert bootstrap.browsers_ready() is True


def test_partial_download_is_not_ready(tmp_path, monkeypatch):
    _complete(tmp_path / "chromium-1223")
    (tmp_path / "chromium_headless_shell-1223").mkdir()  # INSTALLATION_COMPLETE 없음
    monkeypatch.setattr(bootstrap.subprocess, "run", _fake_run(tmp_path))
    assert bootstrap.browsers_ready() is False


def test_dry_run_failure_is_not_ready(monkeypatch):
    monkeypatch.setattr(bootstrap.subprocess, "run",
                        lambda *a, **kw: SimpleNamespace(returncode=1, stdout="", stderr="x"))
    assert bootstrap.browsers_ready() is False


def test_dry_run_utf8_korean_path_survives_cp949_locale(tmp_path, monkeypatch):
    # 한국어 Windows(cp949 로캘)에서 dry-run 출력의 Install location 은 UTF-8 이라
    # 로캘 디코딩이면 리더 스레드가 죽고 stdout 이 None 이 된다 (#18).
    # 실제 subprocess 처럼, 인코딩을 안 주면 cp949 로 디코딩해 그 상황을 재현한다.
    root = tmp_path / "한글사용자"
    raw = _dry_run(root).encode("utf-8")

    def run(cmd, *args, **kwargs):
        try:
            stdout = raw.decode(kwargs.get("encoding", "cp949"),
                                errors=kwargs.get("errors", "strict"))
        except UnicodeDecodeError:
            stdout = None  # 디코딩 실패 시 실제 subprocess 가 돌려주는 값
        return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(bootstrap.subprocess, "run", run)
    dirs = bootstrap._required_browser_dirs("playwright")
    assert dirs == [root / "chromium-1223", root / "chromium_headless_shell-1223"]


def test_dry_run_stdout_none_is_not_ready(monkeypatch):
    # 디코딩이 어떤 이유로든 실패해 stdout 이 None 이어도 AttributeError 로
    # 죽지 않고 '알 수 없음'(None)으로 떨어져야 한다.
    monkeypatch.setattr(bootstrap.subprocess, "run",
                        lambda *a, **kw: SimpleNamespace(returncode=0, stdout=None, stderr=None))
    assert bootstrap._required_browser_dirs("playwright") is None
    assert bootstrap.browsers_ready() is False


def test_checks_playwright_and_patchright(tmp_path, monkeypatch):
    calls = []
    _complete(tmp_path / "chromium-1223")
    _complete(tmp_path / "chromium_headless_shell-1223")
    monkeypatch.setattr(bootstrap.subprocess, "run", _fake_run(tmp_path, calls))
    bootstrap.browsers_ready()
    assert {c[2] for c in calls} == {"playwright", "patchright"}
    assert all(c[3:] == ["install", "--dry-run", "chromium"] for c in calls)


def test_install_forces_scrapling_past_its_sentinel(monkeypatch):
    # scrapling install 은 센티넬이 있으면 아무것도 안 한다. 빌드가 빠졌으면 --force 로 부른다.
    states = iter([False, True])
    calls = []
    monkeypatch.setattr(bootstrap, "browsers_ready", lambda: next(states))
    monkeypatch.setattr(bootstrap, "scrapling_exe", lambda: "scrapling")
    monkeypatch.setattr(bootstrap, "run",
                        lambda cmd: calls.append(cmd) or SimpleNamespace(returncode=0))
    assert bootstrap.do_browser_deps(skip=False, force=False) == (True, None)
    assert calls == [["scrapling", "install", "--force"]]


def test_install_that_leaves_builds_missing_fails(monkeypatch):
    monkeypatch.setattr(bootstrap, "browsers_ready", lambda: False)
    monkeypatch.setattr(bootstrap, "scrapling_exe", lambda: "scrapling")
    monkeypatch.setattr(bootstrap, "run", lambda cmd: SimpleNamespace(returncode=0))
    ok, nxt = bootstrap.do_browser_deps(skip=False, force=False)
    assert ok is False
    assert "patchright install chromium" in nxt
