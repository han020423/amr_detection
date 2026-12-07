"""젯슨 Edge-LLM 상태 안내 LLM 서버(노드의 llm_server·jetson_edge_llm 백엔드와 같은 규약, 줄 단위 JSON over TCP).

~/Desktop/llm_c30 에 두고 ~/Desktop/vlm 에서 .venv-edgellm 파이썬으로 돌린다(11/30 c30_jetson.py와 같은 모델·엔진 캐시).
  cd ~/Desktop/vlm && PYTHONPATH=~/Desktop/vlm/.cache/video/python .venv-edgellm/bin/python ~/Desktop/llm_c30/sv_llm_server.py --listen 0.0.0.0:39511
모델: ~/Desktop/llm_c30/models/Qwen3-4B-Instruct-2507_int4_awq (11/30 양자화본, 새로 양자화 안 함)
엔진 캐시: ~/Desktop/llm_c30/engines (운영 VLM 캐시 아님). 운영 VLM 설정·엔진·코드는 읽지도 바꾸지도 않는다.
  들어옴: {"system", "user", "max_tokens", "shots": [[u, a], ...]}
  나감:   시작 때 {"ready": true, "name"}, 이후 {"text", "info": {"prompt", "gen"}, "ms"} 또는 {"error"}
남은 메모리(/proc/meminfo MemAvailable)를 0.5초마다 out/sv_mem_<시각>.jsonl, 요청마다 out/sv_req_<시각>.jsonl.
"""
import argparse
import json
from pathlib import Path
import socket
import sys
import threading
import time

ROOT = Path('/home/hana/Desktop/vlm')
sys.path.insert(0, str(ROOT))
H = Path(__file__).resolve().parent
MODEL = H / 'models' / 'Qwen3-4B-Instruct-2507_int4_awq'


def mem_logger(path, stop):
    with open(path, 'w') as f:
        while not stop.is_set():
            kv = dict(line.split(':', 1) for line in open('/proc/meminfo'))
            f.write(json.dumps({'t': round(time.time(), 2), 'avail_mb': int(kv['MemAvailable'].split()[0]) // 1024}) + '\n')
            f.flush()
            time.sleep(.5)


class Model:
    def __init__(self, path=MODEL, vision=False, context_cache=False):
        from experimental.server import LLM, SamplingParams
        self.SP = SamplingParams
        t = time.time()
        kw = dict(max_image_tokens=768, max_image_tokens_per_image=768) if vision else {}  # 이미지도 받는 모델(Qwen3.5)은 c26_jetson과 같은 값
        if context_cache:  # 12/03: 앞부분이 같은 입력(지시문·예시)의 KV를 재사용(Edge-LLM context cache, 기본 꺼짐)
            kw['context_cache_config'] = {'enabled': True}
        self.m = LLM(model=str(path), cache_dir=str(H / 'engines'), engine_cache_max_size_gb=12, max_input_len=4096,
                     max_kv_cache_capacity=4096, max_batch_size=1, **kw)
        self.reuse = context_cache
        print('load', round(time.time() - t, 1), flush=True)
        self.sys_role = True
        self.name = Path(path).name + '(edge-llm)'

    def _msgs(self, system, user, shots):
        tx = lambda s: [{'type': 'text', 'text': s}]  # noqa: E731
        turns = []
        for u, a in shots:
            turns += [{'role': 'user', 'content': tx(u)}, {'role': 'assistant', 'content': tx(a)}]
        if self.sys_role:
            return [{'role': 'system', 'content': tx(system)}] + turns + [{'role': 'user', 'content': tx(user)}]
        if turns:  # system 역할을 못 받으면 지시문을 첫 사용자 글 앞에 붙인다(c26_jetson과 같은 방식)
            turns[0] = {'role': 'user', 'content': tx(system + '\n\n' + shots[0][0])}
            return turns + [{'role': 'user', 'content': tx(user)}]
        return [{'role': 'user', 'content': tx(system + '\n\n' + user)}]

    def chat(self, system, user, max_tokens, shots, guided=None):
        kw = {}
        if guided:  # v23 ⑦: Edge-LLM 출력 제한(guided_decoding), 예 {'regex': '...'}
            from experimental.server.runtime.engine import _normalize_guided_decoding
            kw['guided_decoding'] = _normalize_guided_decoding(guided)
        sp = self.SP(max_tokens=max_tokens, temperature=0, top_k=-1, seed=1, reuse_context=self.reuse, **kw)
        try:
            r = self.m.chat(self._msgs(system, user, shots), sp)
        except Exception as e:
            if not self.sys_role:
                raise
            print('system 역할 안 됨, 지시문을 사용자 글에 붙임:', e, flush=True)
            self.sys_role = False
            r = self.m.chat(self._msgs(system, user, shots), sp)
        return r.text, {'prompt': r.prompt_tokens, 'gen': len(r.token_ids), 'system_role': self.sys_role}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--listen', default='0.0.0.0:39511')
    ap.add_argument('--model', default=str(MODEL), help='모델 폴더(12/03: Qwen3-1.7B_int4_awq, qwen35_08b 복사본)')
    ap.add_argument('--vision', action='store_true', help='이미지도 받는 모델(글로만 씀)')
    ap.add_argument('--context-cache', action='store_true', help='앞부분 KV 재사용 켜기(reuse_context=True)')
    a = ap.parse_args()
    (H / 'out').mkdir(exist_ok=True)
    tag = time.strftime('%H%M%S')
    stop = threading.Event()
    threading.Thread(target=mem_logger, args=(H / 'out' / f'sv_mem_{tag}.jsonl', stop), daemon=True).start()
    m = Model(a.model, a.vision, a.context_cache)
    m.chat('Answer briefly.', 'Say ok.', 4, [])
    log = open(H / 'out' / f'sv_req_{tag}.jsonl', 'w')
    host, port = a.listen.rsplit(':', 1)
    srv = socket.create_server((host, int(port)))
    print(f'LLM 서버 대기: {a.listen} ({m.name})', flush=True)
    hello = json.dumps({'ready': True, 'name': m.name}) + '\n'
    try:
        while True:
            conn, addr = srv.accept()
            print('접속', addr, flush=True)
            with conn, conn.makefile('r', encoding='utf-8') as fi, conn.makefile('w', encoding='utf-8') as fo:
                fo.write(hello)
                fo.flush()
                for line in fi:
                    if not line.strip():
                        continue
                    try:
                        r = json.loads(line)
                        t0 = time.perf_counter()
                        text, info = m.chat(r['system'], r['user'], r.get('max_tokens', 160), [tuple(x) for x in r.get('shots', [])], r.get('guided'))
                        res = {'text': text, 'info': info, 'ms': round((time.perf_counter() - t0) * 1e3)}
                        if m.reuse:
                            try:
                                cc = m.m.get_context_cache_metrics()
                                res['info']['cache'] = {k: getattr(cc, k) for k in dir(cc) if not k.startswith('_') and isinstance(getattr(cc, k), (int, float))}
                            except Exception as e:  # 지표가 없으면 시간만
                                res['info']['cache'] = repr(e)[:80]
                    except Exception as e:
                        res = {'error': repr(e)}
                    log.write(json.dumps({'t': round(time.time(), 2), **{k: v for k, v in res.items() if k != 'text'}}) + '\n')
                    log.flush()
                    fo.write(json.dumps(res) + '\n')
                    fo.flush()
            print('접속 끝', flush=True)
    finally:
        stop.set()
        m.m.close()


if __name__ == '__main__':
    main()
