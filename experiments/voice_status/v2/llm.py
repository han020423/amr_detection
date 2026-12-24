"""v2 LLM 실행부(Qwen3 글 모델, transformers, 개발 PC). where는 v1과 같이 devpc만 연결돼 있다."""
import os


class HFText:
    def __init__(self, path):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForCausalLM.from_pretrained(path, dtype=torch.bfloat16).to('cuda').eval()
        self.name = os.path.basename(path.rstrip('/\\'))

    def chat(self, system, user, max_tokens=160, shots=()):
        msgs = [{'role': 'system', 'content': system}]
        for u, a in shots:
            msgs += [{'role': 'user', 'content': u}, {'role': 'assistant', 'content': a}]
        msgs.append({'role': 'user', 'content': user})
        # 12/24: Qwen3(1.7B 등 생각 모드 있는 모델)는 생각 모드를 끔(12/23 판단 모드 시험과 같음). 2507 Instruct는 템플릿에 없어 그대로
        ids = self.tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors='pt', enable_thinking=False).to('cuda')
        with self.torch.inference_mode():
            out = self.model.generate(ids, max_new_tokens=max_tokens, do_sample=False, temperature=None, top_p=None, top_k=None)
        gen = out[0, ids.shape[1]:]
        return self.tok.decode(gen, skip_special_tokens=True), {'prompt': int(ids.shape[1]), 'gen': int(gen.shape[0])}

    def memory_mb(self):
        return round(self.torch.cuda.max_memory_allocated() / 2**20)


def make(spec, where='devpc'):
    if where != 'devpc':
        raise SystemExit(f'실행 위치 {where} 는 아직 연결하지 않았다.')
    kind, _, rest = spec.partition(':')
    if kind == 'none':
        return None
    if kind == 'hf':
        return HFText(rest)
    raise SystemExit(f'모르는 LLM: {spec}')
