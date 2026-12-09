# 상태 안내(amr_status_voice 0.26.0) 실제 AMR 설치 안내 — IPC + 젯슨 (12/09 정리)

새로 생기는 것은 세 폴더뿐이다: IPC `~/amr_status_voice_ws`(노드)·`~/amr_status_voice`(실행 스크립트·설정·로그), 젯슨 `~/amr_status_llm`(LLM 서버, 12/08 0.26.0 설치됨).
실제 AMR 제어 코드·VLM 저장소·jetson.launch는 고치지 않는다.
**안전**: 노드는 받기만 하고 자기 출력 토픽 4개(`/amr/voice/text`, `/amr/voice/text_plain`, `/amr/status/text`, `/amr/status/summary`)만 발행한다. 제어 토픽 발행·서비스·액션 호출은 없다(코드 확인 시험 `test/test_safety.py`).

**제어가 돌고 있을 때 하지 말 것**: IPC에서 빌드(colcon build), 파일 교체, 프로세스 종료는 **제어(주행)를 멈춘 상태에서만** 한다. 노드 켜기·끄기(아래 스크립트), preflight(읽기만)는 주행 중에도 된다.

## 1. 준비물
| 어디 | 무엇 |
|---|---|
| IPC | ROS 2 Jazzy, AI 쪽 VLM 저장소 `~/vlm_git`(c817a93 이후, `packaging/ipc/scripts/ipc_env.bash`) |
| IPC | 의존 패키지: rclpy·std/geometry/nav/sensor/visualization/diagnostic/action/lifecycle_msgs·rcl_interfaces·vision_msgs·nav2_msgs(없으면 충돌 감시·액션 피드백만 건너뜀)·python3-yaml·rosbag2_py(preflight 녹화 점검용) |
| IPC | 이 저장소 `ros_ws/src/amr_status_voice`(브랜치 claude/voice-status-20261130-37edbd 커밋 그대로) |
| 젯슨 | `~/amr_status_llm`(서버 0.26.0, 모델 Qwen3-1.7B_int4_awq) — 이미 설치됨. 새 장비면 `tools/jetson/amr_status_llm/README.txt` |

## 2. IPC 설치(제어 멈춘 상태)
```bash
mkdir -p ~/amr_status_voice_ws/src && cp -r <저장소>/ros_ws/src/amr_status_voice ~/amr_status_voice_ws/src/
```
```bash
cd ~/amr_status_voice_ws && source /opt/ros/jazzy/setup.bash && colcon build
```
```bash
mkdir -p ~/amr_status_voice && cp ~/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/ipc/* ~/amr_status_voice/ && cp ~/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/config/status_voice_amr.yaml ~/amr_status_voice/ && chmod +x ~/amr_status_voice/*.sh
```
- 바꿀 곳은 `~/amr_status_voice/env.sh` 하나다.
  - `JETSON_LLM`: 젯슨 주소:39511
  - `LIFT_PRESENT`: 리프트형 true, 컨베이어형 false
  - `VLM_ENV`: AI 쪽 ipc_env.bash 경로
- 토픽 이름·타입이 다르면 `~/amr_status_voice/status_voice_amr.yaml`의 `topics.remap`·`topics.types`를 고친다. 배터리·리프트 토픽은 가칭이다.

## 3. 젯슨 LLM 서버 켜기
- 순서: VLM(jetson.launch, 운영 그대로) → LLM 서버.
```bash
bash ~/amr_status_llm/start.sh
```
```bash
bash ~/amr_status_llm/status.sh
```
- 정상: `접속 인사: {"ready": true, ...}`. 남은 메모리(available)는 VLM과 같이 1GB 넘게(12/08 측정 최소 2.2GB).

## 4. preflight(IPC, 읽기만 — 주행 중에도 됨)
```bash
source ~/vlm_git/packaging/ipc/scripts/ipc_env.bash && source ~/amr_status_voice_ws/install/setup.bash && ros2 run amr_status_voice preflight --config ~/amr_status_voice/status_voice_amr.yaml --llm $(. ~/amr_status_voice/env.sh; echo $JETSON_LLM) --json ~/amr_status_voice/logs/preflight.json
```
- 표에 나오는 것: 받을 토픽 64개(VLM 설명 1개는 끔)마다 받음 / 있음·0건 / 없음 / 타입다름 / 타입없음, DDS 환경, 젯슨 LLM 응답, 노드 출력 토픽이 비어 있는지.
- "없음"·"타입다름"이 배터리·리프트 등 중요한 토픽이면 yaml의 remap·types를 고친 뒤 다시 돌린다.
- 받은 녹화(rosbag)도 점검할 수 있다: `... preflight --config <yaml> --bag <rosbag 폴더>`.
- 노드를 켜기 전에 돌린다. LLM 서버는 접속을 하나만 받아서, 노드가 켜져 있으면 연결을 한 번 끊는다(노드는 자동으로 다시 접속).

## 5. 노드 켜기·확인·끄기(주행 중에도 됨)
```bash
bash ~/amr_status_voice/start_status_voice.sh
```
- 시작 로그에 `LLM: jetson_edge_llm (있음), 판 v23_bprime ... 고침 사람 True 간격 5.0s AI로그 True 주변먼저 True 미리 False 다시출발 True`와 `구독 N개`가 보이면 정상이다.
```bash
bash ~/amr_status_voice/status_status_voice.sh
```
- 직접 볼 때(ipc_env.bash를 source한 터미널): `ros2 topic echo /amr/status/text`(몇 초마다 JSON), `ros2 topic echo /amr/voice/text_plain`(출발·정지·도착·리프트 때 한 문장), `ros2 topic echo /amr/status/summary`(도착 때).
```bash
bash ~/amr_status_voice/stop_status_voice.sh
```

## 6. 되돌리기
- IPC: `stop_status_voice.sh` 뒤 `~/amr_status_voice_ws`·`~/amr_status_voice`를 지우면 끝이다(제어 멈춘 상태에서. 다른 파일은 바꾸지 않았다).
- 젯슨: `bash ~/amr_status_llm/stop.sh`(이 서버만 끔). 지우려면 `~/amr_status_llm`을 지운다(VLM 파일 안 바꿈).
- ACS로 보내는 기능은 없다.

## 참고
- 기본 설정(0.26.0): B′ 지시문, 고침1 사람 디바운스·관제 5초 간격, 고침2 AI 노드 오류 따로(`ai_delay`), 고침3 주변 안내 먼저, "다시 출발" 안내, VLM 설명 끔, 미리 만들기 끔.
- LLM 서버가 끊기면 노드는 틀 문장으로 계속 내고, 서버가 다시 뜨면 다음 요청부터 자동으로 LLM으로 돌아온다(12/08 확인). 서버는 요청 없이 30초가 지난 연결과 사라진 연결을 스스로 정리한다.
- 측정: 12/07~08 리허설(노트북 IPC 역할) `experiments/voice_status/RESULT_20261207_v23_opts.md`, 모델 성능 `experiments/voice_status/results/model_doc_20261208/`.
- 제어 쪽 전달: `CONTROL_HANDOFF.md`.
