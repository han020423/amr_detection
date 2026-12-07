"""확인 (1) 오프라인 글자 비교(12/07 v23 B′ 반영). ROS 필요 없음.
experiments/voice_status/v23/dump_cases23.py가 꺼낸 시험 사례(스냅샷 f·사실 글·LLM 원문·시험 결과)를 노드 Writer23.write_facts에 넣고
  - 관제 사용자 글(사실 글 문장형 + [Facts])이 시험과 같은지
  - 관제·주변 LLM 문장(검사 전)과 검사 결과, 나가는 문장(검사 통과면 LLM, 아니면 틀 문장)이 시험과 글자까지 같은지
를 본다. LLM은 부르지 않고 시험 때 원문을 그대로 돌려준다(주변 재사용은 끔).
    python tools/compare_v23.py <cases.pkl>... [--ago]      (--ago: 전→동안 검사를 켠 노드 기본값으로 다른 곳만 따로 셈)
"""
import os
import pickle
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from amr_status_voice import writer23  # noqa: E402


class ReplayLLM:
    name = 'replay'

    def __init__(self):
        self.outs, self.users = None, []

    def chat(self, system, user, max_tokens=160, shots=()):
        self.users.append(user)
        who = 'control' if 'control room' in system else 'public'
        return self.outs[who], {'prompt': 0, 'gen': 0}


def main():
    ago = '--ago' in sys.argv
    files = [a for a in sys.argv[1:] if not a.startswith('--')]
    llm = ReplayLLM()
    w = writer23.Writer23(llm, 'v23_bprime', ago_check=ago, cache=writer23.PublicCache(0))
    tot = {'n': 0, 'user_same': 0, 'ctl_llm_same': 0, 'okC_same': 0, 'out_same': 0, 'pub_n': 0, 'pub_same': 0, 'pub_ok_same': 0}
    diffs = []
    for p in files:
        for c in pickle.load(open(p, 'rb')):
            llm.outs, llm.users = c['outs'], []
            r = w.write_facts(c['f'], c['facts'], c['purpose'])
            tot['n'] += 1
            u = [x for x in llm.users if x.startswith('[Facts]') and x == c['user_control']]
            tot['user_same'] += bool(u)
            tot['ctl_llm_same'] += r.get('control_llm') == c['control']
            okc = r.get('check_control', {}).get('ok')
            tot['okC_same'] += okc == c['okC']
            out_test = c['control'] if c['okC'] else c['control_tmpl']
            tot['out_same'] += r['control'] == out_test
            if c['purpose']:
                tot['pub_n'] += 1
                tot['pub_same'] += r.get('public_llm') == c['public']
                tot['pub_ok_same'] += r.get('check_public', {}).get('ok') == c['public_ok']
            if okc != c['okC'] or r['control'] != out_test or not u:
                diffs.append((c['key'], c['okC'], okc, r.get('check_control', {}).get('why'), c['control']))
    print('사례', tot['n'], '| 관제 사용자 글 같음', tot['user_same'], '| 관제 LLM 문장 같음', tot['ctl_llm_same'],
          '| 관제 검사 결과 같음', tot['okC_same'], '| 나가는 관제 문장 같음', tot['out_same'],
          '| 주변', tot['pub_n'], '문장 같음', tot['pub_same'], '검사 같음', tot['pub_ok_same'])
    for d in diffs[:20]:
        print('  다름', d)
    return 0 if not diffs else 1


if __name__ == '__main__':
    sys.exit(main())
