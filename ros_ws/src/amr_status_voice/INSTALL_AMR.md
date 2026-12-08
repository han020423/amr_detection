# 상태 안내(amr_status_voice) 실제 AMR 설치 안내 — IPC + 젯슨 (12/07)

이 순서와 설정으로 12/07 리허설(노트북 192.168.0.17이 IPC 역할)을 30분 돌렸다. 결과는 `experiments/voice_status/RESULT_20261207_v23_rehearsal.md`에 있다.
실제 AMR·IPC 제어 코드와 VLM 저장소·jetson.launch는 고치지 않는다. 새로 생기는 것은 IPC `~/amr_status_voice_ws`와 젯슨 `~/amr_status_llm` 두 폴더뿐이다.

## 0. 준비물
| 어디 | 무엇 | 비고 |
|---|---|---|
| IPC | ROS 2 Jazzy, `vlm_git`(c817a93 이후, `packaging/ipc/scripts/ipc_env.bash`), amr_vision 작업공간 | AI 쪽이 이미 쓰는 것 |
| IPC | 이 저장소의 `ros_ws/src/amr_status_voice` (git 커밋 그대로) | |
| 젯슨 | VLM 설치(`~/Desktop/vlm`: `.venv-edgellm`, `.cache/video/python`) | 읽기만 한다 |
| 젯슨 | `~/amr_status_llm` 폴더(이 패키지 `tools/jetson/amr_status_llm/`) + 모델 `Qwen3-1.7B_int4_awq`(1.3GB, 11/30 양자화본) | 모델은 개발 PC `C:\Users\RND-001\llm_models\Qwen3-1.7B_int4_awq` 또는 젯슨 `~/Desktop/llm_c30/models/`에서 복사 |

## 1. 젯슨: LLM 서버 (VLM과 따로 실행, 사용자 결정 "가")
```bash
mkdir -p ~/amr_status_llm/models && cp <패키지>/tools/jetson/amr_status_llm/* ~/amr_status_llm/ && chmod +x ~/amr_status_llm/*.sh
```
```bash
cp -a <모델 폴더>/Qwen3-1.7B_int4_awq ~/amr_status_llm/models/
```
- 띄우는 순서: VLM(`jetson.launch.py`, 운영 그대로) → LLM 서버. 처음 시작 때만 엔진을 만든다(약 1~4분).
```bash
bash ~/amr_status_llm/start.sh
```
```bash
bash ~/amr_status_llm/status.sh
```
- 확인: `접속 인사: {"ready": true, "name": "Qwen3-1.7B_int4_awq(edge-llm)"}`, `free -m`의 available이 1GB 넘는지(VLM과 같이).
- 끄기(이 서버만): `bash ~/amr_status_llm/stop.sh`. 주소·모델 바꾸기는 `env.sh`만.

## 2. IPC: 노드 설치
```bash
mkdir -p ~/amr_status_voice_ws/src && cp -r <저장소>/ros_ws/src/amr_status_voice ~/amr_status_voice_ws/src/
```
```bash
cd ~/amr_status_voice_ws && source /opt/ros/jazzy/setup.bash && colcon build
```
- 설정: `install/amr_status_voice/share/amr_status_voice/config/status_voice_amr.yaml`을 복사해 고친다(바꿀 곳 3가지).
  - `lift_present`: 리프트형(HA-AMR-001) true, 컨베이어형(HA-AMR-002) false
  - `llm.server`: 젯슨 주소:39511
  - `topics.remap` / `topics.types`: 실제 토픽 이름·타입이 설계(README 받는 토픽 표)와 다를 때만. 배터리 `/amr/battery`·리프트 `/amr/lift_state`는 가칭이다.
- 메시지 패키지: `nav2_msgs`가 없으면 충돌 감시 상태·액션 피드백(남은 거리) 토픽을 건너뛴다(로그에 "건너뛴 토픽"). 실제 IPC는 nav2가 있어 그대로 받는다.

## 3. IPC: 실행 (AI 쪽과 같은 통신: domain 61, Fast DDS, 주소 제한 없음)
```bash
source ~/vlm_git/packaging/ipc/scripts/ipc_env.bash && source ~/amr_status_voice_ws/install/setup.bash && ros2 launch amr_status_voice status_voice.launch.py config:=<고친 status_voice_amr.yaml>
```
- 순서: 젯슨 VLM → 젯슨 LLM 서버 → IPC 카메라·객체탐지(amr_vision)·VLM 중계(ipc.launch) → 이 노드.
- 노드가 받는 AI 입력은 `/amr/vision/detections`뿐이다(VLM 설명은 `inputs.vlm: false`로 받지 않음).

## 4. 확인
| 무엇 | 어떻게 | 정상 |
|---|---|---|
| 노드 시작 로그 | launch 화면 | `LLM: jetson_edge_llm (있음), 판 v23_bprime ... VLM 줄 False`, `구독 N개` |
| 출력 토픽 | `ros2 topic echo /amr/status/text` | 몇 초마다 JSON, 상태가 바뀌면 `mode: template` 뒤 `mode: llm` |
| 주변 안내 | `ros2 topic echo /amr/voice/text_plain` | 출발·정지·도착·리프트 때 한 문장 |
| 요약 | `ros2 topic echo /amr/status/summary` | 도착 때 |
| LLM 끊김 | 젯슨 `stop.sh` | 노드는 계속, 출력 `mode: template`, `why`에 연결 끊김 → `start.sh` 뒤 다음 요청부터 `llm` |

## 12/07 고침 설정 — 0.25.0부터 기본 켬(12/08 사용자 결정, 결과 `experiments/voice_status/RESULT_20261207_v23_opts.md`)
- `status_voice_amr.yaml`에 고침1(`llm.people_debounce: true`, `llm.min_interval_s: 5.0`), 고침2(`inputs.ai_rosout_separate: true`), 고침3(`llm.voice_first: true`)이 켜져 있다. 끄려면 각각 `false` / `0.0` / `false` / `false`로 바꾼다.
- `llm.voice_prebuilt`(미리 만들기)는 나중 후보라 꺼 둔다.
- 0.26.0: `voice.restart_after_stop: true`(정지 안내 뒤 "다시 출발"도 냄, 끄려면 false).
- 0.26.0: 젯슨 `~/amr_status_llm/sv_llm_server.py`는 이 패키지의 새 파일로 바꿔야 한다(요청 없이 30초면 연결 끊기, keepalive, 새 접속 우선; `--idle-timeout`으로 조정). 젯슨 반영은 다음 리허설 때 한다.

## 알려진 문제 (12/07 리허설, 고치기 전)
- 실제 카메라에서는 관제 LLM 요청이 2초마다 1번꼴로 많다(사람 거리 흔들림·AI 노드 ERROR 로그). 그래서 LLM 주변 안내가 2~7초 늦고, VLM 4B가 1.5배 느려진다. 틀 문장 안내는 1.3초 안이다. 고칠 방법은 RESULT_20261207_v23_rehearsal.md의 "고칠 것" 참고.
- (0.26.0에서 고침) LLM 서버는 한 번에 한 접속만 받아서, IPC가 갑자기 사라지면(절전·네트워크) 그 접속을 붙잡았다. 지금은 30초 시간 제한과 새 접속 우선으로 풀린다. 옛 서버 파일이면 `status.sh`가 "접속 안 됨"일 때 `stop.sh` 뒤 `start.sh`.

## 5. 되돌리기
- IPC: 노드를 끄고(Ctrl+C) `~/amr_status_voice_ws`를 지우면 끝(다른 파일 안 바꿈).
- 젯슨: `bash ~/amr_status_llm/stop.sh` 뒤 `~/amr_status_llm`을 지우면 끝(VLM 파일 안 바꿈).
- ACS로 보내는 기능은 이 노드에 없다(출력은 ROS 토픽 4개뿐).
