"""close_chrome_cdp 회귀 검사. Chrome 대신 같은 인자를 가진 파이썬 프로세스를 쓴다."""
import socket
import subprocess
import sys

import pytest

import chrome_cdp


# Windows 경로는 taskkill 로 모든 chrome.exe 를 끄므로 여기서 실행하지 않는다.
@pytest.mark.skipif(sys.platform == "win32", reason="pkill 경로 전용")
def test_close_chrome_cdp_returns_after_process_exits():
    # Chrome 처럼 종료 신호를 받고 잠시 뒤에 끝나는 프로세스
    child = ("import signal, sys, time\n"
             "signal.signal(signal.SIGTERM, lambda *_: (time.sleep(0.5), sys.exit(0)))\n"
             "print('up', flush=True)\n"
             "signal.pause()")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-c", child, f"--remote-debugging-port={port}"],
                            stdout=subprocess.PIPE)
    try:
        proc.stdout.readline()
        chrome_cdp.close_chrome_cdp(port=port)
        assert proc.wait(timeout=0.2) == 0
    finally:
        proc.kill()
        proc.communicate()
