"""ft4(12/22): 모터 사건 관제 문장 영어 모으기. 노드와 같은 사실 글·지시문(motor_watch, 추정 끔)으로 LLM(개발 PC Qwen3-4B)을 바로 불러
검사(check_llm)를 통과한 문장과 확정 영어 문장(fault_sentence·issue_sentence en)을 모은다. 상황 값(종류·쪽·코드·하던 일·출발 뒤 초·경유지·배터리·직전 일·경고)을 바꿔 여러 번.
  python collect_motor_en.py <amr_status_voice 패키지 폴더> <LLM 모델 폴더> <출력 jsonl> [개수 160] [seed 7]
"""
import json
import random
import sys

PKG, MODEL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
N = int(sys.argv[4]) if len(sys.argv) > 4 else 160
SEED = int(sys.argv[5]) if len(sys.argv) > 5 else 7
sys.path.insert(0, PKG)
from amr_status_voice import llm_backends  # noqa: E402
from amr_status_voice import motor_watch as MW  # noqa: E402

FAULT_TEXTS = [('Node {n} Heartbeat stale', True), ('Node {n} TPDO1 stale', True), ('Node {n} EMCY 0x{c}', True), ('Node {n} TPDO1 vendor fault', True),
               ('drive not NMT Operational', False), ('STOP verification timeout', False), ('RPDO zero stop: actual RPM verification timeout', False),
               ('serial RX backlog', False), ('serial framing backlog', False), ('unexpected external CAN command or command echo', False),
               ('Node {n} error code 0x{c}', True), ('Node {n} fault during Enable', True), ('brake resistor hot', False), (None, False)]
CODES = ['2310', '3210', '7500', '8130', '4310', '5530', '7121', '8611']
DRIVES = ['moving', 'moving', 'moving', 'rotating', 'idle', 'arrived', 'stopped', 'planning']
PREV = [None, ('start', None), ('rotate', None), ('arrive', 'final goal'), ('obstacle_stop', None), ('replan', None), ('acs_ok', 'drive start request accepted')]


def make_case(rnd):
    if rnd.random() < 0.45:
        kind = rnd.choice(['no_turn', 'one_side', 'one_side', 'spin'])
        side = rnd.choice(['left', 'right']) if kind == 'one_side' else None
        a = rnd.choice([120, 180, 250, 300, 420, 600, 954])
        if kind == 'spin':
            ap, ac = [0, 0], [-rnd.randint(55, 400), rnd.randint(55, 400)]
        elif kind == 'no_turn':
            ap, ac = [-a, a], [-rnd.randint(0, 9), rnd.randint(0, 9)]
        else:
            follow = rnd.randint(int(a * 0.85), a)
            ac = [-rnd.randint(0, 9), follow] if side == 'left' else [-follow, rnd.randint(0, 9)]
            ap = [-a, a]
        ev = {'type': 'issue', 'issue': {'id': 1, 'kind': kind, 'side': side, 'applied': ap, 'actual': ac}}
        fixed = MW.issue_sentence(ev['issue'], 'en'), MW.issue_sentence(ev['issue'], 'ko')
    else:
        tmpl, has_node = rnd.choice(FAULT_TEXTS)
        m = {'fault': True, 'status': 'DISARMED'}
        if tmpl:
            m['first_error'] = tmpl.format(n=rnd.choice([1, 2]), c=rnd.choice(CODES))
        elif rnd.random() < 0.4:
            m['motor_error_codes'] = {str(rnd.choice([1, 2])): int(rnd.choice(CODES), 16)}
        if rnd.random() < 0.3:
            k = rnd.choice(['ack', 'encoder'])
            m[f'last_{k}_warning'] = f'Node {rnd.choice([1, 2])} {k} timeout'
            m[f'{k}_warning_count'] = rnd.randint(1, 6)
        info = MW.fault_info(m)
        ev = {'type': 'fault', 'info': info}
        fixed = MW.fault_sentence(info, 'en'), MW.fault_sentence(info, 'ko')
    d = rnd.choice(DRIVES)
    ctx = {'drive': d, 'location': None, 'wp_left': rnd.choice([None, 1, 2, 3, 4, 5]) if d in ('moving', 'rotating') else None,
           'since_start_s': rnd.choice([1, 2, 3, 5, 6, 8, 12, 15, 21, 34, 47]) if d in ('moving', 'rotating') else None,
           'prev_event': None, 'battery': rnd.choice([None, 15, 18, 27, 45, 62, 70, 83, 96])}
    pe = rnd.choice(PREV)
    if pe:
        ctx['prev_event'] = (pe[0], pe[1], rnd.choice([1, 2, 4, 7, 11, 25]))
    return ev, ctx, fixed


def main():
    rnd = random.Random(SEED)
    model = llm_backends.make('hf_inproc', MODEL)
    seen, n_ok, n_all = set(), 0, 0
    with open(OUT, 'w', encoding='utf-8', newline='\n') as out:
        for i in range(N):
            ev, ctx, fixed = make_case(rnd)
            if fixed[0] not in seen:
                seen.add(fixed[0])
                out.write(json.dumps({'text': fixed[0], 'fixed_ko': fixed[1], 'src': 'fixed', 'kind': ev['type']}, ensure_ascii=False) + '\n')
            facts = MW.llm_facts({}, ev, ctx, False)
            sys_, user = MW.llm_prompt(facts, fixed[0], False)
            raw, _ = model.chat(sys_, user, 160)
            text = MW.clean(raw)
            ok, why = MW.check_llm(text, ev, facts, False)
            n_all += 1
            if ok and text not in seen:
                seen.add(text)
                n_ok += 1
                out.write(json.dumps({'text': text, 'fixed': fixed[0], 'fixed_ko': fixed[1], 'facts': facts, 'src': 'llm', 'kind': ev['type']},
                                     ensure_ascii=False) + '\n')
            print(i, ok, why, '|', text, flush=True)
    print('llm', n_all, 'ok new', n_ok, 'lines', len(seen))


if __name__ == '__main__':
    main()
