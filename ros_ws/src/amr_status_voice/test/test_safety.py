"""안전 확인(12/09): 실제 AMR에서 도는 노드는 출력 토픽 5개만 발행하고, 제어 쪽 서비스·액션을 부르거나 만들지 않는다. ROS 필요 없음(코드 읽기).
- 발행: node.py의 create_publisher는 out.voice·out.voice_plain·out.voice_plain_ko(12/14 한국어)·out.status·out.summary 5개 + lockstep 시험 전용(/amr/status_voice/test/done,
  tick_mode=lockstep일 때만) 하나뿐이다. replay.py(가짜 AMR 발행기)는 시험 도구라 실제 AMR 실행(status_voice_node·launch)에 들어가지 않는다.
- 서비스·액션: create_client·create_service·ActionServer·call_async가 패키지 어디에도 없다.
  액션 클라이언트는 하나뿐이다(12/09 구조 변경 A): llm_backends.RosActionLLM이 젯슨 LLM 노드의 문장 만들기 액션
  amr_llm_msgs/GenerateText(/amr/llm/generate_text)를 부른다. 제어 쪽 액션·서비스는 부르지 않는다.
- preflight는 구독만 한다(create_publisher 없음).
"""
import ast
import os

PKG = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'amr_status_voice')
FORBIDDEN = ('create_client', 'create_service', 'ActionClient', 'ActionServer', 'call_async', 'call', 'send_goal_async')
ALLOWED = {('llm_backends.py', 'ActionClient'), ('llm_backends.py', 'send_goal_async')}  # RosActionLLM(LLM 액션)만


def _calls(path):
    tree = ast.parse(open(path, encoding='utf-8').read())
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, 'id', '')
            out.append((name, n))
        elif isinstance(n, ast.Name) and n.id in ('ActionClient', 'ActionServer'):
            out.append((n.id, n))
    return out


def _files():
    for root, _, fs in os.walk(PKG):
        if 'engine_v6' in root:
            continue
        for f in fs:
            if f.endswith('.py'):
                yield os.path.join(root, f)


def test_no_service_or_action_anywhere():
    bad = [(os.path.basename(p), name) for p in _files() for name, _ in _calls(p) if name in FORBIDDEN
           and (os.path.basename(p), name) not in ALLOWED]
    assert not bad, bad


def test_only_action_client_is_llm():
    src = open(os.path.join(PKG, 'llm_backends.py'), encoding='utf-8').read()
    tree = ast.parse(src)
    clients = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == 'ActionClient']
    assert len(clients) == 1
    assert ast.unparse(clients[0].args[1]) == 'GenerateText'  # 문장 만들기 액션만
    assert "'/amr/llm/generate_text'" in src


def test_node_publishes_only_outputs():
    pubs = [n for name, n in _calls(os.path.join(PKG, 'node.py')) if name == 'create_publisher']
    topics = []
    for n in pubs:
        t = n.args[1]
        topics.append(ast.unparse(t))
    assert sorted(topics) == sorted(["g('out.voice')", "g('out.voice_plain')", "g('out.voice_plain_ko')", "g('out.status')",
                                     "g('out.summary')", "'/amr/status_voice/test/done'", "g('out.voice_cancel')"]), topics  # 12/14 한국어 글만 토픽, 12/22 장애물 문장 끊기 요청
    src = open(os.path.join(PKG, 'node.py'), encoding='utf-8').read()
    i = src.index("'/amr/status_voice/test/done'")
    assert "if self.mode == 'lockstep'" in src[src.rfind('\n        if ', 0, i) - 200:i]  # 시험 토픽은 lockstep일 때만


def test_preflight_and_tools_do_not_publish():
    for f in ('preflight.py', 'core.py', 'llm_backends.py', 'convert.py', 'writer23.py'):
        assert not [n for name, n in _calls(os.path.join(PKG, f)) if name == 'create_publisher'], f
