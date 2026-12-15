# 상태 안내(amr_status_voice 0.28.0, 구조 변경 A + 한국어 12/14) 실제 AMR 설치 안내 — IPC + 젯슨 (12/09, 12/15 보완)

> 12/15 보완: 저장소·번역 모델 받기(1절), 번역 켜기(2-1), **제어가 Cyclone + loopback 전용인 IPC(AMR-02)에서의 통신 설정 G안(2-2)**,
> 젯슨 명령 source 줄·peer(3절), ros2 데몬(4절), AI 환경 파일 경로가 장비마다 다름(1·4절). 노트북 이식 테스트(12/15 오전)에서 빠졌던 점들이다.

새로 생기는 것: IPC `~/amr_status_voice_ws`(노드 + 액션 정의 amr_llm_msgs)·`~/amr_status_voice`(설정·로그). 젯슨은 VLM 저장소 launch 옵션 `llm_enable:=true`로 LLM 노드(jetson_llm.py)를 켠다(구조 변경 A, 0.26.1 TCP 방식은 태그 voice-v0.26.1-20261209로 되돌림).
실제 AMR 제어 코드·VLM 저장소·jetson.launch는 고치지 않는다.
**안전**: 노드는 받기만 하고 자기 출력 토픽 5개(`/amr/voice/text`, `/amr/voice/text_plain`, `/amr/voice/text_plain_ko`, `/amr/status/text`, `/amr/status/summary`)만 발행한다. 제어 토픽 발행·서비스·액션 호출은 없다(코드 확인 시험 `test/test_safety.py`).

**제어가 돌고 있을 때 하지 말 것**: IPC에서 빌드(colcon build), 파일 교체, 프로세스 종료는 **제어(주행)를 멈춘 상태에서만** 한다. 노드 켜기·끄기(아래 launch), preflight(읽기만)는 주행 중에도 된다.

## 1. 준비물
| 어디 | 무엇 |
|---|---|
| IPC | ROS 2 Jazzy, AI 쪽 VLM 저장소(c817a93 이후). AI 환경 파일 `ipc_env.bash` 경로는 **장비마다 다르다**: 노트북 `~/vlm_git/packaging/ipc/scripts/ipc_env.bash`, AMR-02 `~/Desktop/amr/vlm/scripts/ipc_env.bash`. 아래 `<ipc_env>`는 그 경로 |
| IPC | 의존 패키지: rclpy·std/geometry/nav/sensor/visualization/diagnostic/action/lifecycle_msgs·rcl_interfaces·vision_msgs·nav2_msgs(없으면 충돌 감시·액션 피드백만 건너뜀)·python3-yaml·rosbag2_py(preflight 녹화 점검용) |
| IPC | 이 저장소 main의 `ros_ws/src/amr_status_voice`·`ros_ws/src/amr_llm_msgs`. 받기: `git clone https://github.com/han020423/amr_detection.git ~/amr_detection`(private, 접근 권한 필요) 또는 개발 PC에서 두 폴더만 복사(`scp -r`). 아래 `<저장소>`는 그 경로 |
| IPC | (한국어 번역을 켤 때) 번역 모델 `models/quickmt_en_ko_voice_ft3_20261214/`(197MB, Git LFS). 받기: 저장소에서 `git lfs pull --include "models/quickmt_en_ko_voice_ft3_20261214/*"`(git-lfs 필요) 또는 개발 PC 저장소의 그 폴더를 복사. `model.bin` 해시(sha256) 앞자리 `6d0d0186c1505860`이면 맞다 |
| IPC | (한국어 번역을 켤 때) 번역 프로그램 ctranslate2·sentencepiece. **따로 설치하지 않고 VLM이 설치한 `.pylib/translate`를 노드 PYTHONPATH에 넣는다**: 노트북 `~/vlm_git/.pylib/translate`, AMR-02 `~/hana-vlm-integration/2_vlm_IPC/.pylib/translate` |
| 젯슨 | VLM 저장소 main(93498be 이후: scripts/jetson_llm.py, launch llm_enable) + 이 저장소 `ros_ws/src/amr_llm_msgs`를 VLM 빌드에 더함. 모델·엔진은 `~/amr_status_llm/models`·`engines`(12/08 설치) 그대로 씀. **12/09 젯슨 운영 폴더에 반영 끝**(백업 `~/vlm_backup_20261209_before_027`) |

## 2. IPC 설치(제어 멈춘 상태)
```bash
mkdir -p ~/amr_status_voice_ws/src && cp -r <저장소>/ros_ws/src/amr_status_voice <저장소>/ros_ws/src/amr_llm_msgs ~/amr_status_voice_ws/src/
```
```bash
cd ~/amr_status_voice_ws && source /opt/ros/jazzy/setup.bash && colcon build
```
```bash
mkdir -p ~/amr_status_voice/logs && cp ~/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/config/status_voice_amr.yaml ~/amr_status_voice/
```
- 기체 종류는 켤 때 launch 인자로 준다: 리프트형(HA-AMR-001) `lift_present:=true`, 컨베이어형(HA-AMR-002) `lift_present:=false`.
- 젯슨 LLM은 ROS 2 액션(기본)이라 yaml에 주소를 적지 않는다. 노드가 젯슨과 같은 Fast DDS로 통하면 된다: 제어도 Fast DDS(또는 AI 환경으로 제어 토픽이 보임)면 `<ipc_env>`, 제어가 Cyclone + loopback 전용이면 2-2 G안.
- 토픽 이름·타입이 다르면 `~/amr_status_voice/status_voice_amr.yaml`의 `topics.remap`·`topics.types`를 고친다. 배터리·리프트 토픽은 가칭이다.

### 2-1. 한국어 번역 켜기(선택)
```bash
mkdir -p ~/amr_status_voice/models && cp -r <저장소>/models/quickmt_en_ko_voice_ft3_20261214 ~/amr_status_voice/models/
```
- `~/amr_status_voice/status_voice_amr.yaml`의 `ko.translate_model`에 **절대 경로**(`~` 안 됨)를 적는다: `/home/<사용자>/amr_status_voice/models/quickmt_en_ko_voice_ft3_20261214`, `ko.threads: 2`.
- 노드를 켤 때 번역 프로그램 경로를 PYTHONPATH에 더한다(5절 명령의 `PYTHONPATH=<translate_pylib>:$PYTHONPATH`). 빠지면 노드가 `No module named 'ctranslate2'`를 한 번 남기고 한국어 틀 문장만 낸다.

### 2-2. 통신 설정 — 제어가 Cyclone + loopback 전용인 IPC(AMR-02)
AMR-02 제어는 Cyclone DDS, domain 61, loopback(`lo`)만 쓴다. 이때
- 노드를 Cyclone으로 두면 제어 토픽은 받지만 젯슨 LLM(Fast DDS) 액션을 부르지 못한다(RMW가 다르면 서비스·액션이 안 통함, 12/15 IPC 확인).
- AI 기존 Fast DDS 설정(`<ipc_env>`)으로는 젯슨은 보이지만 IPC 안의 Cyclone 제어 참가자를 못 찾는다(Fast DDS가 이더넷 주소만 알려 lo만 쓰는 Cyclone이 답하지 못함).
- 그래서 **노드만** 아래 Fast DDS 설정(G안)으로 켠다: UDP만(SHM 안 씀), 자기 주소로 127.0.0.1과 IPC 이더넷 주소를 **둘 다** 알리고, 처음 찾을 곳은 127.0.0.1 참가자 인덱스 0~95(제어 Cyclone `MaxAutoParticipantIndex` 95와 같은 범위)와 젯슨.
  12/15 IPC 실측(시험 전용 토픽 150초): Cyclone 발행 → 수신 10Hz·빠짐 0·지연 1~2ms·첫 수신 1.1초, 같은 프로세스에서 젯슨 LLM 3건 모두 약 0.7초. 제어·VLM 설정은 바꾸지 않는다.

**AMR-02는 제어 저장소 `hana-amr-conveyor` 브랜치 `feature/ai-status-voice`의 `ai_status_voice/`(이 노드 실행 사본)를 쓰면 된다.** 그 launch가 이 설정 파일을 켤 때 만든다:
```bash
ros2 launch amr_status_voice ai_status_voice.launch.py ipc_addr:=<IPC 이더넷 주소> jetson_peer:=<젯슨 주소>
```
(설치·번역 모델 위치는 그 폴더 README. 파일은 `~/.ros/ai_status_voice/fastdds_ai_status_voice.xml`로 생긴다.)

다른 IPC에서 이 저장소 launch(5절)로 직접 쓸 때는 설정 파일을 만들고 환경 변수를 준다:
```bash
IPC=<IPC 이더넷 주소> JETSON=<젯슨 주소> python3 - > ~/amr_status_voice/fastdds_g.xml <<'PY'
import os
ipc, jet = os.environ["IPC"], os.environ["JETSON"]
loc = "".join(f"<locator><udpv4><address>{a}</address></udpv4></locator>" for a in ("127.0.0.1", ipc))
peers = "".join(f"<locator><udpv4><address>127.0.0.1</address><port>{22660 + 2 * i}</port></udpv4></locator>" for i in range(96))  # domain 61 참가자 0~95
peers += f"<locator><udpv4><address>{jet}</address></udpv4></locator>"
print(f"""<?xml version="1.0" encoding="utf-8"?>
<profiles xmlns="http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles">
  <transport_descriptors><transport_descriptor><transport_id>udp</transport_id><type>UDPv4</type>
    <interfaceWhiteList><address>127.0.0.1</address><address>{ipc}</address></interfaceWhiteList></transport_descriptor></transport_descriptors>
  <participant profile_name="amr_status_voice" is_default_profile="true"><rtps>
    <defaultUnicastLocatorList>{loc}</defaultUnicastLocatorList>
    <builtin><metatrafficUnicastLocatorList>{loc}</metatrafficUnicastLocatorList><initialPeersList>{peers}</initialPeersList></builtin>
    <userTransports><transport_id>udp</transport_id></userTransports><useBuiltinTransports>false</useBuiltinTransports>
  </rtps></participant>
</profiles>""")
PY
```
```bash
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=61 ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT ROS_STATIC_PEERS= \
       FASTRTPS_DEFAULT_PROFILES_FILE=$HOME/amr_status_voice/fastdds_g.xml FASTDDS_DEFAULT_PROFILES_FILE=$HOME/amr_status_voice/fastdds_g.xml
```
- 이 환경은 노드를 켜는 터미널에서만 쓴다(`<ipc_env>`를 source하지 않음 — 그쪽이 ROS_STATIC_PEERS·LOCALHOST·다른 설정 파일을 덮어씀).
- 제어 Cyclone 참가자가 96개를 넘으면 `range(96)`을 넓힌다. 도메인이 61이 아니면 포트 22660을 `7400 + 250 × 도메인 + 10`으로 바꾼다.

## 3. 젯슨: VLM 빌드에 액션 정의 더하기(한 번, VLM 멈춘 상태) → LLM 켜기
```bash
cd ~/Desktop/vlm && source /opt/ros/jazzy/setup.bash && colcon --log-base .cache/ros2_build_log build --base-paths <amr 저장소>/ros_ws/src/amr_llm_msgs --packages-select amr_llm_msgs --build-base .cache/ros2_build --install-base ros2_install
```
- 12/09 젯슨 운영 폴더에는 이미 했다(VLM 저장소 main 파일 반영 + vlm_bridge·amr_llm_msgs colcon 빌드). 다른 젯슨에 새로 할 때만 다시 한다.
- 켜기: 운영 명령에 `llm_enable:=true`를 더하고, 상대 IPC 주소가 VLM 설정(`config/ipc_vlm.json`의 `jetson_peer`)과 다르면 `peer:=<IPC 주소>`를 붙인다. VLM이 준비(MODEL_READY·SITUATION_READY)된 뒤 LLM 노드가 뜬다.
```bash
cd ~/Desktop/vlm && source /opt/ros/jazzy/setup.bash && source ros2_install/setup.bash && ros2 launch vlm_bridge jetson.launch.py situation_enable:=true llm_enable:=true peer:=<IPC 주소>
```
- 끄기: 그 터미널에서 Ctrl+C. 뒤에서 켰으면 launch 프로세스(`ros2 launch vlm_bridge jetson.launch.py`)의 프로세스 그룹에 SIGINT를 보내고, 안 꺼지면 SIGTERM. `pgrep -af "jetson_|ros2 launch"`로 남은 것이 없는지 본다.
- LLM 노드가 죽어도 VLM은 계속 돈다(launch 전체를 끄지 않음). 상태는 `/diagnostics`의 `jetson_llm`, 기록은 `~/Desktop/vlm/results/ipc_vlm/llm_<시각>/`.
- 남은 메모리(available)는 VLM과 같이 1GB 넘게(12/08 측정 최소 2.2GB).
- 예전 TCP 서버(`~/amr_status_llm/start.sh`)는 IPC yaml을 `llm.backend: jetson_edge_llm`으로 되돌릴 때만 쓴다(둘을 같이 켜면 메모리 2배이니 하나만).

## 4. preflight(IPC, 읽기만 — 주행 중에도 됨)
```bash
source <ipc_env> && source ~/amr_status_voice_ws/install/setup.bash && ros2 run amr_status_voice preflight --config ~/amr_status_voice/status_voice_amr.yaml --no-llm --json ~/amr_status_voice/logs/preflight.json
```
- 표에 나오는 것: 받을 토픽 64개(VLM 설명 1개는 끔)마다 받음 / 있음·0건 / 없음 / 타입다름 / 타입없음, DDS 환경, 젯슨 LLM 응답, 노드 출력 토픽이 비어 있는지.
- "없음"·"타입다름"이 배터리·리프트 등 중요한 토픽이면 yaml의 remap·types를 고친 뒤 다시 돌린다.
- 받은 녹화(rosbag)도 점검할 수 있다: `... preflight --config <yaml> --bag <rosbag 폴더>`.
- 노드를 켜기 전에 돌린다. LLM 확인(`--llm 주소:포트`)은 예전 TCP 방식(jetson_edge_llm)일 때만 한다. ROS 액션 방식은 `ros2 action list -t | grep generate_text`로 `/amr/llm/generate_text [amr_llm_msgs/action/GenerateText]`가 보이면 된다.
- `ros2 action list`·`ros2 topic list`가 멈추면 ros2 데몬이 안 떠 있는 것이다: `ros2 daemon start` 뒤 다시 한다(12/15 노트북).
- 2-2 G안을 쓰는 IPC는 preflight도 `<ipc_env>` 대신 2-2의 환경 변수로 돌린다(제어 토픽이 보여야 함).
- preflight는 노드 출력 토픽을 4개만 본다(한국어 `/amr/voice/text_plain_ko`는 보지 않음 — 켠 뒤 5절 출력 보기로 확인).

## 5. 노드 켜기·확인·끄기(주행 중에도 됨) — 표준: ros2 launch
VLM과 같은 방식이다. 터미널에서 켜고, 끌 때는 그 터미널에서 Ctrl+C.
```bash
source <ipc_env> && source ~/amr_status_voice_ws/install/setup.bash && PYTHONPATH=<translate_pylib>:$PYTHONPATH ros2 launch amr_status_voice status_voice.launch.py config:=$HOME/amr_status_voice/status_voice_amr.yaml lift_present:=true
```
- 컨베이어형은 `lift_present:=false`. `<translate_pylib>`는 1절 번역 프로그램 경로(번역을 안 켜면 `PYTHONPATH=…` 빼도 됨).
- 제어가 Cyclone + loopback 전용인 IPC는 `source <ipc_env>` 대신 2-2 환경 변수로(AMR-02는 제어 저장소의 `ai_status_voice.launch.py`).
- 끌 때 Ctrl+C 뒤 `KeyboardInterrupt` Traceback이 한 번 나올 수 있다(LLM 연결 정리 중, 노드는 꺼짐 — 고칠 예정).
- 시작 로그에 `LLM: ros_action (있음), 판 v23_bprime ... 고침 사람 True 간격 5.0s AI로그 True 주변먼저 True 미리 False 다시출발 True`와 `구독 N개`가 보이면 정상이다. 번역을 켰으면 `한국어 번역 모델: …`도 보인다.
- 젯슨 LLM이 아직 안 떴으면 틀 문장으로 내다가, 뜨면 다음 요청부터 LLM으로 바뀐다(순서 상관없음).
- 출력 보기(같은 환경을 source한 다른 터미널): `ros2 topic echo /amr/voice/text_plain`(출발·정지·도착·리프트 때 한 문장, 한국어는 `/amr/voice/text_plain_ko`), `ros2 topic echo /amr/status/text`(관제, 몇 초마다 JSON), `ros2 topic echo /amr/status/summary`(도착 때·5분마다).
- 노드가 떠 있는지: `ros2 node list | grep amr_status_voice`.
- 터미널을 닫아도 계속 돌아야 하면 7절(systemd)로 한다. `tools/ipc/`의 start/stop/status 스크립트는 systemd 등록 전까지 쓰는 **임시** 방법이다(`share/amr_status_voice/ipc/`, env.sh에 경로·리프트 설정).

## 6. 되돌리기
- IPC: 노드를 끄고(Ctrl+C, systemd면 `sudo systemctl disable --now amr_status_voice`) `~/amr_status_voice_ws`·`~/amr_status_voice`를 지우면 끝이다(제어 멈춘 상태에서. 다른 파일은 바꾸지 않았다). AMR-02 사본은 `~/ai_status_voice_ws`·`~/ai_status_voice`·`~/.ros/ai_status_voice`.
- 젯슨: `llm_enable:=true`를 빼고 launch하면 예전과 똑같다(노드 목록이 같음을 확인). 0.26.1(TCP)로 되돌리려면 IPC를 태그 voice-v0.26.1-20261209로 설치하고 `~/amr_status_llm/start.sh`.
- ACS로 보내는 기능은 없다.

## 7. 부팅 때 자동 시작(systemd, 준비만 — 등록은 사용자가 sudo로)
ROS 2에서 백그라운드·자동 시작의 표준은 systemd가 `ros2 launch`를 실행하는 것이다. 서비스 파일: `share/amr_status_voice/systemd/amr_status_voice.service`(저장소 `tools/systemd/`).
1. 파일 안 `<user>`를 IPC 사용자 이름으로, `lift_present`를 기체에 맞게 바꾼다.
2. 등록·켜기(sudo, 제어와 무관하지만 처음 한 번은 5절 launch로 정상 동작을 먼저 확인):
```bash
sudo cp ~/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/systemd/amr_status_voice.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now amr_status_voice
```
- 상태: `systemctl status amr_status_voice`, 로그: `journalctl -u amr_status_voice -f`, 끄기: `sudo systemctl stop amr_status_voice`, 자동 시작 해제: `sudo systemctl disable amr_status_voice`.
- 끌 때 Ctrl+C와 같은 신호(SIGINT)를 보내고 15초 안에 안 꺼지면 강제로 끈다. 노드가 죽으면 5초 뒤 다시 켠다.
- systemd로 켜면 5절처럼 터미널에서 또 켜지 않는다(안내가 두 번 나감).

## 참고
- 한국어 안내(`ko.enable: true`, 기본, 0.28.0·12/14): 주변 안내를 한국어 글만 토픽 `/amr/voice/text_plain_ko`로도 내고, JSON 세 토픽에 `text_ko`·`mode_ko`를 붙인다. 기본은 한국어 틀 문장이다. 끄려면 설정 파일에서 `ko.enable: false`(새 토픽이 안 생김, 영어 출력은 그대로).
  - 번역 모델(ft3) 켜기: 1절(받기)·2-1절(위치·설정)·5절(PYTHONPATH). LLM 문장만 번역하고, 검사에 걸리면 틀 문장(`why_ko`). 12/14 실제 구성 테스트: LLM 문장 170개 모두 번역·검사 걸림 0, 주변 안내 번역 약 29ms(노트북 CPU).
- 정지 신호 바로 쓰기(`drive.stop_signal_immediate: true`, 기본, 0.27.0): 제어의 비상정지·감속정지 신호(`/amr/safety/emergency_stopped`·`deceleration_stopped`)가 True면 바퀴 0 1초 확인 없이 정지로 본다.
  - 오프라인 5개 시나리오에서 사람·장애물 정지 안내가 31건 모두 1.0초 당겨졌고, 신호가 False인데 정지로 본 경우는 0이었다.
  - **실제 AMR에서 두 신호가 "속도 0으로 완전히 멈췄을 때만 True"인지는 rosbag·실제 IPC로 확인해야 한다(11/27 제어 답 기준).** 아니면 false로 끈다.
- 기본 설정(0.26.0): B′ 지시문, 고침1 사람 디바운스·관제 5초 간격, 고침2 AI 노드 오류 따로(`ai_delay`), 고침3 주변 안내 먼저, "다시 출발" 안내, VLM 설명 끔, 미리 만들기 끔.
- LLM 서버가 끊기면 노드는 틀 문장으로 계속 내고, 서버가 다시 뜨면 다음 요청부터 자동으로 LLM으로 돌아온다(12/08 확인). 서버는 요청 없이 30초가 지난 연결과 사라진 연결을 스스로 정리한다.
- 측정: 12/07~08 리허설(노트북 IPC 역할) `experiments/voice_status/RESULT_20261207_v23_opts.md`, 모델 성능 `experiments/voice_status/results/model_doc_20261208/`.
- 제어 쪽 전달: `CONTROL_HANDOFF.md`.
