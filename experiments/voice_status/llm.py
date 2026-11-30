"""LLM 실행부. make(spec, where).

spec: 'hf:<폴더>' (Qwen3 글 모델, 예: Qwen3-4B-Instruct-2507) | 'hfvl:<폴더>' (Qwen3-VL을 글로만) | 'http:<주소>|<모델>' (OpenAI 호환, 사내 주소만)
where: 'devpc'(이번 시험) | 'jetson_trt_edgellm' | 'top800b_openvino_igpu' — 뒤 둘은 자리만 있고 아직 연결하지 않았다.
모두 chat(system, user, max_tokens) → (글, {prompt, gen}). 탐욕 풀이(같은 입력 → 같은 답).
hfvl은 LLM 분석 워크트리 experiments/llm_analysis/llm.py 의 HF 클래스(글 전용 적재)를 줄여 옮긴 것이다.
"""
import glob
import ipaddress
import json
import os
import time
import urllib.parse
import urllib.request


class HFText:
    def __init__(self, path):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForCausalLM.from_pretrained(path, dtype=torch.bfloat16).to('cuda').eval()
        self.name = os.path.basename(path.rstrip('/\\'))

    def chat(self, system, user, max_tokens=160):
        msgs = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]
        ids = self.tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors='pt').to('cuda')
        with self.torch.inference_mode():
            out = self.model.generate(ids, max_new_tokens=max_tokens, do_sample=False, temperature=None, top_p=None, top_k=None)
        gen = out[0, ids.shape[1]:]
        return self.tok.decode(gen, skip_special_tokens=True), {'prompt': int(ids.shape[1]), 'gen': int(gen.shape[0])}

    def memory_mb(self):
        return round(self.torch.cuda.max_memory_allocated() / 2**20)


class HFVLText:
    """Qwen3-VL의 글 부분만 올려 쓴다(사진 부분은 싣지 않음)."""

    def __init__(self, path):
        import torch
        from safetensors import safe_open
        from transformers import AutoConfig, AutoTokenizer
        from transformers.models.qwen3_vl.modeling_qwen3_vl import Qwen3VLTextModel
        self.torch = torch
        cfg = AutoConfig.from_pretrained(path)
        self.tok = AutoTokenizer.from_pretrained(path)
        tc = cfg.text_config
        tc._attn_implementation = 'sdpa'
        with torch.device('meta'):
            model = Qwen3VLTextModel(tc)
        state, head = {}, None
        for f in sorted(glob.glob(os.path.join(path, '*.safetensors'))):
            with safe_open(f, 'pt') as h:
                for k in h.keys():
                    if k == 'lm_head.weight':
                        head = h.get_tensor(k).to('cuda')
                    elif k.startswith('model.language_model.'):
                        state[k[len('model.language_model.'):]] = h.get_tensor(k).to(torch.bfloat16).to('cuda')
        miss = model.load_state_dict(state, strict=False, assign=True)
        bad = [k for k in miss.missing_keys if 'rotary' not in k] + list(miss.unexpected_keys)
        if bad:
            raise RuntimeError(f'가중치 이름이 맞지 않음: {bad[:5]}')
        model.rotary_emb = type(model.rotary_emb)(config=tc).to('cuda')
        self.model = model.eval()
        self.head = head if head is not None else model.embed_tokens.weight
        self.eos = {self.tok.convert_tokens_to_ids('<|im_end|>'), self.tok.eos_token_id}
        self.name = os.path.basename(path.rstrip('/\\'))

    def chat(self, system, user, max_tokens=160):
        torch = self.torch
        text = f'<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n'
        ids = self.tok(text, return_tensors='pt').input_ids.to('cuda')
        out = []
        with torch.inference_mode():
            r = self.model(input_ids=ids, use_cache=True)
            past = r.past_key_values
            lg = (r.last_hidden_state[:, -1] @ self.head.T.to(r.last_hidden_state.dtype)).float()
            while len(out) < max_tokens:
                nxt = int(lg.argmax())
                if nxt in self.eos:
                    break
                out.append(nxt)
                r = self.model(input_ids=torch.tensor([[nxt]], device='cuda'), past_key_values=past, use_cache=True)
                past = r.past_key_values
                lg = (r.last_hidden_state[:, -1] @ self.head.T.to(r.last_hidden_state.dtype)).float()
        return self.tok.decode(out), {'prompt': int(ids.shape[1]), 'gen': len(out)}

    def memory_mb(self):
        return round(self.torch.cuda.max_memory_allocated() / 2**20)


class HTTP:
    """OpenAI 호환 서버(젯슨·TOP800B에 서버를 띄울 때). 사내 주소만."""

    def __init__(self, url, model):
        host = urllib.parse.urlparse(url).hostname or ''
        try:
            local = ipaddress.ip_address(host).is_private
        except ValueError:
            local = host == 'localhost'
        if not local:
            raise SystemExit(f'{host} 는 사내 주소가 아니다.')
        self.url, self.model, self.name = url.rstrip('/') + '/chat/completions', model, model

    def chat(self, system, user, max_tokens=160):
        body = {'model': self.model, 'max_tokens': max_tokens, 'temperature': 0,
                'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]}
        req = urllib.request.Request(self.url, json.dumps(body).encode(), {'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
        u = d.get('usage') or {}
        return d['choices'][0]['message']['content'], {'prompt': u.get('prompt_tokens'), 'gen': u.get('completion_tokens')}


def make(spec, where='devpc'):
    if where != 'devpc':
        raise SystemExit(f'실행 위치 {where} 는 아직 연결하지 않았다(12/03~04 장비 실측 때 붙일 자리). 지금은 devpc만.')
    kind, _, rest = spec.partition(':')
    if kind == 'none':
        return None
    if kind == 'hf':
        return HFText(rest)
    if kind == 'hfvl':
        return HFVLText(rest)
    if kind == 'http':
        url, _, model = rest.partition('|')
        return HTTP(url, model or 'default')
    raise SystemExit(f'모르는 LLM: {spec}')
