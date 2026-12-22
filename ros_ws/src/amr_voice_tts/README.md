# amr_voice_tts — 상태 안내 음성(TTS) 노드 (12/15, WBS 4.2.4)

상태 안내 노드(amr_status_voice)가 내는 `/amr/voice/text`(JSON)의 `text_ko`·`priority`를 받아 MeloTTS 한국어(OpenVINO)로 소리를 낸다.
따로 패키지로 둔 이유: 무거운 음성 모델·글 처리 의존성(약 0.5GB)을 상태 안내 노드와 나눠, 음성만 따로 켜고 끄고 고칠 수 있게.

- 받기: `/amr/voice/text`(`/amr/voice/text_plain_ko` 대신 — 우선순위가 필요해서). 내기: `/amr/voice/speaking`(Bool, 말하는 동안 True).
- 합성: OpenVINO FP16, 스레드 2, 말 속도 1.2, 시작할 때 한 번 컴파일(약 2초). 소리 재생은 `pw-play`(PipeWire), 음량은 시스템 값 그대로.
- 캐시: 같은 글은 만든 소리를 다시 씀. 틀 문장 39개(`config/prewarm_ko.txt`, `tools/make_prewarm.py`가 ko.py 틀에서 뽑음)는 켠 뒤 뒤에서 미리 만듦.
- 우선순위: priority 1(비상정지·모터 오류)이 오면 말하던 것을 끊고 바로. 상태 안내 노드가 낸 뒤 5초 넘게 밀린 안내는 버림(`max_age_s`).

## 켜기(기본 꺼짐)
```bash
ros2 launch amr_voice_tts voice_tts.launch.py enable:=true model_dir:=<모델 폴더> melo_src:=<MeloTTS 소스> tts_pylib:=<글 처리 패키지 폴더>
```
또는 상태 안내 노드와 같이: `ros2 launch amr_status_voice status_voice.launch.py ... tts:=true tts_model_dir:=… tts_melo_src:=… tts_pylib:=…`.
시험은 `play_mode:=file`(소리 대신 `/tmp/amr_voice_tts_out/NNNN.wav` + 소리 길이만큼 기다림), `log_path:=<jsonl>`(안내마다 받음→소리 시작 ms·캐시·끊김·버림).

## 필요한 것
| 무엇 | 크기 | 비고 |
|---|---|---|
| 모델 폴더 `melo_kr_ov/` | 283MB | `bert_fp16.xml/bin`(197MB, kykim/bert-kor-base 1~10층), `synth_fp16.xml/bin`(80MB), `config.json`(MeloTTS-Korean), `hf/`(BERT 토크나이저 파일만) — 만드는 법 `experiments/voice_status/tts_openvino/convert.py` |
| MeloTTS 소스 `melo/` | 22MB | `melo.text`(글 정규화·g2p)만 씀. 일본어 import를 뺀 판(cleaner.py·__init__.py) |
| 파이썬 패키지 | 약 240MB | openvino·numpy(IPC에 있음) + transformers(토크나이저만 씀)·tokenizers·huggingface_hub·g2pkk·nltk·python-mecab-ko·python-mecab-ko-dic(108MB)·jamo·num2words·anyascii |
| `pw-play` | — | PipeWire(IPC에 있음) |

AMR-02 IPC(12/15 설치): `~/ai_status_voice/tts/`에 `melo_kr_ov/`(283MB)·`melo_src/melo`(22MB)·`pylib/`(203MB, 개발 PC venv에서 36개 배포판만 복사 — numpy·openvino·scipy는 IPC 것, torch 안 씀)·
`nltk_data/`(cmudict 4.6MB, melo_src 옆이면 melo_ov가 알아서 씀). 켜기: `ros2 launch amr_status_voice ai_status_voice.launch.py … tts:=true`(경로 기본값이 위 폴더).
문장 하나 시험: `python3 test/pub_one.py '<문장>' [priority]`.

## 시험(개발 PC WSL, 12/15)
`test/pub_scenario.py`: 처음 문장 → 같은 문장 → 틀 문장 → 합성 중 priority 1 → 재생 중 priority 1 → 7초 묵은 안내 → 3개 연달아.
결과: 받음→소리 시작 처음 975~1440ms(합성), 캐시·틀 0ms, 재생 중 priority 1은 1.5초에 끊고 0ms에 시작, 합성 중 priority 1은 합성이 끝난 뒤 300ms에 시작,
5초 넘은 안내 버림, `/amr/voice/speaking` 13번 바뀜(끝은 False).
