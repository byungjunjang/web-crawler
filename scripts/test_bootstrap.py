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
