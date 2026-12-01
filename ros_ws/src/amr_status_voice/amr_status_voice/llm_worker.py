"""LLM 일꾼(별도 프로세스). 노드와 표준 입출력으로 줄 단위 JSON을 주고받는다. ROS가 필요 없다.

  python llm_worker.py --model <모델 폴더>
  들어옴: {"system", "user", "max_tokens", "shots": [[u, a], ...]}
  나감:   시작 때 {"ready": true, "name"}, 이후 {"text", "info": {"prompt", "gen"}, "ms"} 또는 {"error"}

모델 코드는 v6 시험과 같은 engine_v6/v2/llm.py(HFText: Qwen3 bf16, greedy)를 쓴다.
개발 PC WSL에 transformers가 없으면 Windows 쪽 파이썬(.venv)으로 이 파일을 돌릴 수 있다(README).
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'engine_v6', 'v2'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True)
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
    out.write(json.dumps({'ready': True, 'name': m.name}) + '\n')
    out.flush()
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            r = json.loads(line)
            t0 = time.perf_counter()
            text, info = m.chat(r['system'], r['user'], r.get('max_tokens', 160), [tuple(x) for x in r.get('shots', [])])
            res = {'text': text, 'info': info, 'ms': round((time.perf_counter() - t0) * 1e3)}
        except Exception as e:
            res = {'error': repr(e)}
        out.write(json.dumps(res) + '\n')
        out.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main())
