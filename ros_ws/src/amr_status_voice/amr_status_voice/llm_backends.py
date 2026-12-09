"""LLM 백엔드. 엔진이 부르는 모양은 하나: chat(system, user, max_tokens, shots) → (글, {'prompt': n, 'gen': n}).

| backend | 설명 |
|---|---|
| none | LLM 없이 틀 문장만 |
| hf_inproc | 노드 프로세스 안에서 transformers(v6 시험과 같은 코드 v2/llm.py HFText). 노드 파이썬에 torch·transformers 필요 |
| hf_worker | 별도 프로세스(llm_worker.py)에서 transformers. 노드와 줄 단위 JSON으로 주고받음. 일꾼 명령을 설정으로 바꿈 |
| llm_server | 이미 떠 있는 일꾼 서버(llm_worker.py --listen)에 TCP로 접속. 개발 PC는 Windows .venv에서 띄움, 나중에 다른 장비(젯슨)도 같은 방식 |
| fixed | 시험용: 늘 같은 빈 답을 바로 돌려줌(사실 글이 오프라인과 같은지 비교할 때). 문장은 틀 문장으로 나감 |
| jetson_edge_llm | 젯슨 Edge-LLM 서버(tools/jetson/sv_llm_server.py = experiments/voice_status/v10/jetson 같은 것, 12/07 기본 Qwen3-1.7B INT4 AWQ + --context-cache)에 TCP로 접속. 규약은 llm_server와 같음, 주소 llm.server(기본 192.168.0.26:39511) |
| openvino | 자리만(TOP800B OpenVINO). 아직 연결 안 함 → 틀 문장으로 |
"""
import json
import os
import shlex
import socket
import subprocess
import sys
import threading

from . import core


class WorkerLLM:
    """별도 프로세스 일꾼. 한 번에 하나씩(LiveEngine의 일꾼 스레드가 차례로 부른다)."""

    def __init__(self, cmd, model_path, log=print, timeout_s=60.0):
        self.log = log
        args = shlex.split(cmd) if isinstance(cmd, str) else list(cmd)
        args += ['--model', model_path]
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, encoding='utf-8', bufsize=1)
        threading.Thread(target=self._err, daemon=True).start()
        self.lock = threading.Lock()
        hello = self._read()
        if not hello or not hello.get('ready'):
            raise RuntimeError(f'LLM 일꾼 시작 실패: {hello}')
        self.name = hello.get('name', 'worker')
        self.timeout_s = timeout_s

    def _err(self):
        for line in self.p.stderr:
            line = line.rstrip()
            if line and 'Loading checkpoint' not in line and 'attention mask' not in line:
                self.log('[LLM 일꾼] ' + line[:300])

    def _read(self):
        line = self.p.stdout.readline()
        return json.loads(line) if line else None

    def chat(self, system, user, max_tokens=160, shots=()):
        with self.lock:
            self.p.stdin.write(json.dumps({'system': system, 'user': user, 'max_tokens': max_tokens, 'shots': list(shots)}) + '\n')
            self.p.stdin.flush()
            r = self._read()
        if r is None:
            raise RuntimeError('LLM 일꾼이 끝났음')
        if 'error' in r:
            raise RuntimeError(r['error'])
        return r['text'], r['info']

    def memory_mb(self):
        return None

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(5)
        except Exception:
            self.p.kill()


class ServerLLM:
    """llm_worker.py --listen 서버에 접속. 끊기면 다음 요청 때 다시 접속한다.
    12/08: 서버가 쉬는 연결을 끊으므로(sv_llm_server --idle-timeout 30초), 이미 맺어 둔 연결로 보낸 요청이 끊김으로 실패하면
    곧바로 다시 접속해 한 번만 다시 보낸다(새로 맺은 연결에서 실패하면 그대로 오류 → 틀 문장). 노드 쪽에도 TCP keepalive."""

    def __init__(self, address, log=print, timeout_s=60.0, lazy=False):
        """lazy=True(12/09, 실제 배치): 처음 접속이 안 돼도 만들고(노드가 서버보다 먼저 떠도 됨), 요청 때마다 다시 접속해 본다.
        그동안 요청은 오류 → 노드는 틀 문장. 서버가 뜨면 다음 요청부터 LLM."""
        self.address, self.log, self.timeout_s = address, log, timeout_s
        self.lock = threading.Lock()
        self.sock = None
        self.reconnects = 0
        self.name = f'server {address}'
        self.connected_at_start = True
        try:
            self._connect()
        except (OSError, RuntimeError, ValueError) as e:
            if not lazy:
                raise
            self.connected_at_start = False
            self.sock = None
            log(f'LLM 서버 {address}에 아직 접속 안 됨({e!r}). 요청 때마다 다시 접속해 봅니다(그동안 틀 문장).')

    def _connect(self):
        host, port = self.address.rsplit(':', 1)
        self.sock = socket.create_connection((host, int(port)), timeout=3.0)
        self.sock.settimeout(self.timeout_s)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        self.fi = self.sock.makefile('r', encoding='utf-8')
        self.fo = self.sock.makefile('w', encoding='utf-8')
        hello = json.loads(self.fi.readline() or 'null')
        if not hello or not hello.get('ready'):
            raise RuntimeError(f'LLM 서버 응답 이상: {hello}')
        self.name = hello.get('name', 'server')

    def _drop(self):
        try:
            self.sock.close()
        except Exception:
            pass
        self.sock = None

    def _send(self, req):
        self.fo.write(req)
        self.fo.flush()
        return self.fi.readline()

    def chat(self, system, user, max_tokens=160, shots=()):
        req = json.dumps({'system': system, 'user': user, 'max_tokens': max_tokens, 'shots': list(shots)}) + '\n'
        with self.lock:
            fresh = self.sock is None
            try:
                if fresh:
                    self._connect()
                line = self._send(req)
            except socket.timeout:
                self._drop()  # 서버가 답을 못 냄(멈춤): 다시 보내지 않음
                raise
            except OSError:
                line = ''
            if not line and not fresh:  # 맺어 둔 연결이 끊겨 있었음 → 다시 접속해 한 번만
                self._drop()
                try:
                    self._connect()
                    self.reconnects += 1
                    line = self._send(req)
                except OSError:
                    self._drop()
                    raise
        if not line:
            self._drop()
            raise RuntimeError('LLM 서버 연결 끊김')
        r = json.loads(line)
        if 'error' in r:
            raise RuntimeError(r['error'])
        return r['text'], r['info']

    def memory_mb(self):
        return None

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


class FixedLLM:
    """시험용: LLM 없이 사실 글 흐름만 확인. 빈 문장을 돌려줘 검사 탈락 → 틀 문장."""
    name = 'fixed'

    def chat(self, system, user, max_tokens=160, shots=()):
        return '{"public": "", "control": ""}', {'prompt': 0, 'gen': 0}

    def memory_mb(self):
        return None


def make(backend, model_path='', worker_cmd='', log=print, server=''):
    """설정으로 백엔드를 만든다. 못 만들면 None(틀 문장만)과 이유를 남긴다."""
    if backend in ('none', '', None):
        return None
    if backend == 'hf_inproc':
        sys.path.insert(0, os.path.join(core.ENGINE_DIR, 'v2'))
        import llm as L2  # v6 시험과 같은 HFText
        m = L2.HFText(model_path)
        m.chat('test', 'ok', 4)
        return m
    if backend == 'hf_worker':
        cmd = worker_cmd or f'{sys.executable} {os.path.join(os.path.dirname(__file__), "llm_worker.py")}'
        return WorkerLLM(cmd, model_path, log)
    if backend == 'fixed':
        return FixedLLM()
    if backend == 'llm_server':
        return ServerLLM(server or '127.0.0.1:39511', log, lazy=True)
    if backend == 'jetson_edge_llm':
        return ServerLLM(server if server and not server.startswith('127.0.0.1') else '192.168.0.26:39511', log, lazy=True)
    if backend in ('openvino',):
        log(f'LLM 백엔드 {backend}는 아직 연결하지 않았습니다. 틀 문장만 냅니다.')
        return None
    raise ValueError(f'모르는 LLM 백엔드: {backend}')
