"""LLM 백엔드. 엔진이 부르는 모양은 하나: chat(system, user, max_tokens, shots) → (글, {'prompt': n, 'gen': n}).

| backend | 설명 |
|---|---|
| none | LLM 없이 틀 문장만 |
| hf_inproc | 노드 프로세스 안에서 transformers(v6 시험과 같은 코드 v2/llm.py HFText). 노드 파이썬에 torch·transformers 필요 |
| hf_worker | 별도 프로세스(llm_worker.py)에서 transformers. 노드와 줄 단위 JSON으로 주고받음. 일꾼 명령을 설정으로 바꿈 |
| llm_server | 이미 떠 있는 일꾼 서버(llm_worker.py --listen)에 TCP로 접속. 개발 PC는 Windows .venv에서 띄움, 나중에 다른 장비(젯슨)도 같은 방식 |
| fixed | 시험용: 늘 같은 빈 답을 바로 돌려줌(사실 글이 오프라인과 같은지 비교할 때). 문장은 틀 문장으로 나감 |
| ros_action | 12/09: 젯슨 LLM 노드(VLM 저장소 jetson.launch llm_enable:=true)에 ROS 2 액션 amr_llm_msgs/GenerateText로. llm.server에 액션 이름(/로 시작, 비우면 /amr/llm/generate_text). 상태가 바뀐 관제 요청은 취소 |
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


class RosActionLLM:
    """12/09 구조 변경 A: 젯슨 LLM 노드(VLM 저장소 scripts/jetson_llm.py, jetson.launch llm_enable:=true)에 ROS 2 액션
    amr_llm_msgs/action/GenerateText로 요청한다. 지시문 종류로 우선순위를 붙인다(주변 0 > 관제 1 > 요약 2).
    cancel_control(): 돌고 있는 관제 요청을 취소한다(상태가 바뀌어 필요 없어졌을 때. 젯슨에서 대기 중이면 바로 빠지고,
    생성 중이면 젯슨이 끝까지 만든 뒤 버린다 — Edge-LLM 생성은 중간에 못 끊음)."""

    def __init__(self, action='/amr/llm/generate_text', log=print, timeout_s=30.0):
        import rclpy
        from rclpy.action import ActionClient
        from rclpy.executors import SingleThreadedExecutor
        from amr_llm_msgs.action import GenerateText
        self.G, self.log, self.timeout_s, self.action = GenerateText, log, timeout_s, action
        self.node = rclpy.create_node('amr_status_voice_llm_client')
        self.client = ActionClient(self.node, GenerateText, action)
        self.ex = SingleThreadedExecutor()
        self.ex.add_node(self.node)
        self._stop = threading.Event()
        self.th = threading.Thread(target=self._spin, daemon=True)
        self.th.start()
        self.inflight = {}  # 순번 → (kind, goal handle)
        self.seq, self.lock = 0, threading.Lock()
        self.reconnects, self.canceled = 0, 0
        self.connected_at_start = self.client.wait_for_server(timeout_sec=3.0)
        self.name = f'ros_action {action}'
        if not self.connected_at_start:
            log(f'LLM 액션 서버 {action}가 아직 없음. 요청 때마다 다시 확인합니다(그동안 틀 문장).')

    def _spin(self):
        import rclpy
        while not self._stop.is_set():
            try:
                self.ex.spin_once(timeout_sec=0.05)
            except Exception:  # 노드 끌 때(Ctrl+C로 ROS 문맥이 먼저 닫힘) 조용히 끝냄(12/09 리허설에서 본 종료 때 Traceback)
                if not rclpy.ok():
                    return
                raise

    @staticmethod
    def kind_of(system):
        s = system or ''
        if '"summary"' in s:  # 요약 지시문에도 'control room'이 있어 먼저 본다
            return 'summary', 2
        if 'control room' in s:
            return 'control', 1
        return 'public', 0

    def _wait(self, fut, timeout):
        ev = threading.Event()
        fut.add_done_callback(lambda _: ev.set())
        if not ev.wait(timeout):
            return None
        return fut.result()

    def chat(self, system, user, max_tokens=160, shots=()):
        if not self.client.server_is_ready() and not self.client.wait_for_server(timeout_sec=1.0):
            raise RuntimeError('LLM 액션 서버 없음')
        kind, prio = self.kind_of(system)
        g = self.G.Goal(kind=kind, system_id='', system=system, user=user, max_tokens=int(max_tokens), priority=prio,
                        shot_user=[u for u, _ in shots], shot_answer=[a for _, a in shots])
        with self.lock:
            self.seq += 1
            n = self.seq
        g.request_id = f'ipc-{n}'
        h = self._wait(self.client.send_goal_async(g), 5.0)
        if h is None or not h.accepted:
            raise RuntimeError('LLM 액션 목표 거절 또는 응답 없음')
        with self.lock:
            self.inflight[n] = (kind, h)
        try:
            r = self._wait(h.get_result_async(), self.timeout_s)
        finally:
            with self.lock:
                self.inflight.pop(n, None)
        if r is None:
            h.cancel_goal_async()
            raise TimeoutError(f'LLM 액션 응답 {self.timeout_s:.0f}초 넘음')
        from action_msgs.msg import GoalStatus
        if r.status == GoalStatus.STATUS_CANCELED:
            raise RuntimeError('LLM 요청 취소됨(상태가 바뀜)')
        res = r.result
        if not res.ok:
            raise RuntimeError(res.error or 'LLM 액션 실패')
        return res.text, {'prompt': res.prompt_tokens, 'gen': res.generated_tokens, 'queue_ms': round(res.queue_ms),
                          'llm_ms': round(res.llm_ms), 'cache_reused': res.cache_reused}

    def cancel_control(self):
        with self.lock:
            hs = [h for k, h in self.inflight.values() if k == 'control']
        for h in hs:
            h.cancel_goal_async()
        self.canceled += len(hs)
        return len(hs)

    def memory_mb(self):
        return None

    def close(self):
        """돌던 spin 스레드를 먼저 끝내고(join) 실행기·액션 클라이언트·노드 순으로 정리(끝날 때 C++ terminate 막기)."""
        self._stop.set()
        self.th.join(2.0)
        for f in (lambda: self.ex.shutdown(timeout_sec=1.0), self.client.destroy, self.node.destroy_node):
            try:
                f()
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
    if backend == 'ros_action':  # 12/09 구조 변경 A: 젯슨 LLM 노드에 ROS 2 액션으로(server에 액션 이름, 비우면 /amr/llm/generate_text)
        return RosActionLLM(server if server and server.startswith('/') else '/amr/llm/generate_text', log)
    if backend in ('openvino',):
        log(f'LLM 백엔드 {backend}는 아직 연결하지 않았습니다. 틀 문장만 냅니다.')
        return None
    raise ValueError(f'모르는 LLM 백엔드: {backend}')
