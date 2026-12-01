"""LLM 일꾼(별도 프로세스). 노드와 줄 단위 JSON을 주고받는다. ROS가 필요 없다.

  python llm_worker.py --model <모델 폴더>                         # 표준 입출력(노드가 직접 띄움: backend hf_worker)
  python llm_worker.py --model <모델 폴더> --listen 127.0.0.1:39511  # TCP 서버(노드가 접속: backend llm_server)
  들어옴: {"system", "user", "max_tokens", "shots": [[u, a], ...]}
  나감:   시작 때 {"ready": true, "name"}, 이후 {"text", "info": {"prompt", "gen"}, "ms"} 또는 {"error"}

모델 코드는 v6 시험과 같은 engine_v6/v2/llm.py(HFText: Qwen3 bf16, greedy)를 쓴다.
개발 PC는 WSL 파이썬에 transformers가 없고 WSL에서 Windows 프로그램 실행 연동도 꺼져 있어, Windows 쪽 .venv로 --listen 서버를 띄운다(README).
"""
import argparse
import json
import os
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'engine_v6', 'v2'))


def answer(m, line):
    try:
        r = json.loads(line)
        t0 = time.perf_counter()
        text, info = m.chat(r['system'], r['user'], r.get('max_tokens', 160), [tuple(x) for x in r.get('shots', [])])
        return {'text': text, 'info': info, 'ms': round((time.perf_counter() - t0) * 1e3)}
    except Exception as e:
        return {'error': repr(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True)
    ap.add_argument('--listen', default='')
    a = ap.parse_args()
    out = sys.stdout
    sys.stdout = sys.stderr  # 모델 라이브러리가 찍는 글이 통신 줄에 섞이지 않게
    try:
        import llm as L2
        m = L2.HFText(a.model)
        m.chat('test', 'ok', 4)
    except Exception as e:
        out.write(json.dumps({'ready': False, 'error': repr(e)}) + '\n')
        out.flush()
        return 1
    hello = json.dumps({'ready': True, 'name': m.name}) + '\n'
    if not a.listen:
        out.write(hello)
        out.flush()
        for line in sys.stdin:
            if line.strip():
                out.write(json.dumps(answer(m, line)) + '\n')
                out.flush()
        return 0
    host, port = a.listen.rsplit(':', 1)
    srv = socket.create_server((host, int(port)))
    print(f'LLM 서버 대기: {a.listen} ({m.name})', file=sys.stderr, flush=True)
    while True:  # 한 번에 한 노드
        conn, addr = srv.accept()
        print(f'접속: {addr}', file=sys.stderr, flush=True)
        with conn, conn.makefile('r', encoding='utf-8') as fi, conn.makefile('w', encoding='utf-8') as fo:
            fo.write(hello)
            fo.flush()
            for line in fi:
                if line.strip():
                    fo.write(json.dumps(answer(m, line)) + '\n')
                    fo.flush()
        print('접속 끝', file=sys.stderr, flush=True)


if __name__ == '__main__':
    sys.exit(main())
