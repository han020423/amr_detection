"""12/08 젯슨 LLM 서버 연결 시간 제한 시험(개발 PC, 가짜 모델). ROS 필요 없음.
서버(tools/jetson/amr_status_llm/sv_llm_server.py --fake-model)를 임시 폴더에 복사해 띄우고 노드 쪽 ServerLLM으로 끊김을 흉내 낸다.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from amr_status_voice.llm_backends import ServerLLM  # noqa: E402

SRV = os.path.join(HERE, '..', 'tools', 'jetson', 'amr_status_llm', 'sv_llm_server.py')


def _free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Server:
    def __init__(self, port, idle=2.0):
        self.dir = tempfile.mkdtemp()
        shutil.copy(SRV, self.dir)
        self.port, self.idle = port, idle

    def start(self):
        self.p = subprocess.Popen([sys.executable, os.path.join(self.dir, 'sv_llm_server.py'), '--fake-model', '--listen',
                                   f'127.0.0.1:{self.port}', '--idle-timeout', str(self.idle)],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                  env=dict(os.environ, PYTHONIOENCODING='utf-8'))
        t_end = time.time() + 10
        while time.time() < t_end:
            try:
                socket.create_connection(('127.0.0.1', self.port), 0.2).close()
                time.sleep(0.2)
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError('서버가 안 뜸')

    def stop(self):
        self.p.kill()
        out = self.p.communicate()[0]
        return out


def test_idle_dead_and_takeover():
    port = _free_port()
    s = Server(port, idle=2.0)
    s.start()
    try:
        a = ServerLLM(f'127.0.0.1:{port}', log=lambda *x: None, timeout_s=5)
        assert a.chat('sys', 'hello', 8)[0] == 'ok: hello'
        # 1 쉬는 연결: 서버가 2초 뒤 끊음 → 다음 요청은 다시 접속해 한 번에 성공
        time.sleep(3)
        assert a.chat('sys', 'after idle', 8)[0] == 'ok: after idle'
        assert a.reconnects == 1
        # 2 죽은 노드 흉내: 연결만 맺고 아무 말 없음(절전·네트워크 끊김) → 새 노드가 바로 접속·답 받음
        dead = socket.create_connection(('127.0.0.1', port))
        t0 = time.time()
        b = ServerLLM(f'127.0.0.1:{port}', log=lambda *x: None, timeout_s=5)
        assert b.chat('sys', 'new node', 8)[0] == 'ok: new node'
        assert time.time() - t0 < 1.0
        dead.close()
    finally:
        out = s.stop()
    assert '요청 없음' in out and '새 접속이 와서 앞 접속을 끊음' in out, out


def test_node_before_server_lazy():
    """12/09: 노드가 서버보다 먼저 떠도(lazy) 만들어지고, 서버가 뜨면 다음 요청부터 답을 받는다."""
    port = _free_port()
    a = ServerLLM(f'127.0.0.1:{port}', log=lambda *x: None, timeout_s=5, lazy=True)
    assert a.connected_at_start is False
    try:
        a.chat('sys', 'early', 8)
        raise AssertionError('서버가 없는데 답이 옴')
    except (RuntimeError, OSError):
        pass
    s = Server(port, idle=30.0)
    s.start()
    try:
        assert a.chat('sys', 'late', 8)[0] == 'ok: late'
    finally:
        s.stop()


def test_server_restart():
    port = _free_port()
    s = Server(port, idle=30.0)
    s.start()
    a = ServerLLM(f'127.0.0.1:{port}', log=lambda *x: None, timeout_s=5)
    assert a.chat('sys', 'one', 8)[0] == 'ok: one'
    s.stop()
    try:  # 서버가 없는 동안: 오류(노드는 틀 문장)
        a.chat('sys', 'down', 8)
        raise AssertionError('서버가 없는데 답이 옴')
    except (RuntimeError, OSError):
        pass
    s.start()
    try:
        assert a.chat('sys', 'back', 8)[0] == 'ok: back'  # 다시 뜨면 다음 요청부터 자동 재접속
    finally:
        s.stop()
