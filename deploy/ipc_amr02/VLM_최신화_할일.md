# VLM을 최신으로 바꾸려면 할 일 (AMR-02 IPC)

2026-12-21. 이번 묶음(`ipc_ai_install.sh`)은 VLM을 바꾸지 않는다. 아래는 VLM 저장소(`han020423/vlm`, 개발 PC `C:\Users\RND-001\prj\vlm`)를 읽고 정리한 것이며 IPC에서 해 보지 않았다.

## 1. 지금 IPC VLM 버전 보기

`ipc_ai_install.sh check` 표의 VLM 줄(후보 `~/Desktop/amr/vlm`, `~/hana-vlm-integration/2_vlm_IPC`, `~/vlm_git`, `~/vlm`)을 본다. `[~/.bashrc가 씀]`이 붙은 설치본이 `ros2 launch vlm_bridge …`로 실제 켜지는 것이다.

| check에 보이는 것 | 들어온 VLM 커밋 | 이 테스트에 필요? |
|---|---|---|
| camera ros 기본 ○ | a181b0b(11/13) | 필요(다리 노드 토픽을 받음) |
| 정지 신호로 시작 ○ | 6bfa39b(11/25) | 필요(`block_trigger:=stop`) |
| 통신: launch가 Fast DDS xml 생성·rmw 선택 | b9c6b45(11/25) | — |
| dds_whitelist ○ | c817a93(11/25) | 필요(기본 꺼짐이어야 제어 신호가 막히지 않음) |
| 기체번호 인자 ○ | 2bf8b54(11/20) | 필요(`acs_serial_number:=HA-AMR-002`) |
| acs_token ○ | c641146(11/23) | 실제 ACS 때 필요 |
| 가짜 ACS 도구 ○ | aaea95b(11/17) | 가짜 ACS 시험에 필요 |
| llm_enable(12/09) ○ | 93498be(12/09) = VLM main 최신 | 젯슨 쪽 기능. IPC에는 없어도 됨 |

- 위 "필요"가 모두 ○면 VLM은 이번 테스트에 그대로 써도 된다.
- 하나라도 ✗면 아래 2절로 최신화한다.

## 2. 최신화 방법(VLM 저장소 방식 그대로)

먼저 지금 설치본 폴더를 통째로 복사해 둔다(예: `cp -a ~/Desktop/amr/vlm ~/Desktop/amr/vlm.bak_$(date +%Y%m%d)`). 제어가 주행 중이 아닐 때 한다.

| 방법 | 개발 PC | IPC |
|---|---|---|
| 압축본 | `packaging/build_ipc_bundle.py`로 `dist/ipc_vlm_ubuntu24.04.tar.gz` 만들고 `packaging/verify_ipc_bundle.py`로 검사 → scp | 쓰고 있는 폴더에 풀기 → `bash packaging/ipc/setup_ipc.sh 192.168.0.26 --skip-packages` |
| git | — | `git pull` 뒤 `bash packaging/ipc/setup_ipc.sh 192.168.0.26 --skip-packages` |

`setup_ipc.sh`가 하는 일(알고 실행할 것):
- `config/ipc_vlm.json`의 `network.ipc_peer`를 젯슨 주소로 바꾼다(원본은 `.cache/ipc_setup/`에 백업)
- `colcon build --packages-select vlm_bridge --install-base ros2_install`
- `~/.bashrc`의 `# BEGIN VLM IPC ENV … # END VLM IPC ENV` 블록을 그 폴더로 바꾼다 → 다른 폴더에 새로 깔면 `~/.bashrc`가 새 폴더를 가리키게 됨
- `--skip-packages`를 빼면 apt(sudo)로 ROS 패키지를 설치함 → 이번에는 빼고 실행
- 번역 모델을 gh release에서 받음(이미 있으면 그대로)

최신화 뒤 확인: `check` 다시 → 위 표 "필요"가 모두 ○, `config/ipc_vlm.json`의 `ipc_peer` 192.168.0.26, `ipc.block_trigger` stop, ACS 토큰 파일(`~/.config/vlm/acs_token`, chmod 600)은 그대로.

## 3. 코드 변경이 필요할 수 있는 것(VLM 저장소에서 할 일)

| 번호 | 언제 | 바꿀 것 |
|---|---|---|
| 1 | 로봇 테스트 4단계에서 VLM이 `/amr/safety/*`를 못 받을 때 | `launch/vlm.launch.py`(73~121행)가 자식 노드 환경에 자기 Fast DDS xml·`ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`·`ROS_STATIC_PEERS=<젯슨>`을 덮어쓴다. 그래서 터미널에서 상태 안내 설정을 줘도 VLM에는 안 먹는다. **인자 하나 추가**: 예 `fastdds_profile:=<xml>`을 주면 xml을 만들지 않고 그 파일을 쓰고, `ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT`, `ROS_STATIC_PEERS=` 비움. 그 xml로 `~/.ros/ai_status_voice/fastdds_ai_status_voice.xml`(상태 안내 launch가 만듦: 127.0.0.1+IPC 주소, 127.0.0.1 참가자 포트 0~95와 젯슨을 처음 찾을 곳으로)을 준다 |
| 1-주의 | 1번을 쓸 때 | 상태 안내 xml은 공유 메모리(SHM)를 끈다(Cyclone과 맞추려고). 그러면 다리 노드 → VLM 영상(10Hz×약 1.5MB)이 UDP loopback으로 간다. 7단계 CPU 확인 필요. 무거우면 xml에 SHM 전송을 더한 VLM용 판을 따로 만든다 |
| 2 | 제어가 정지 신호를 VOLATILE로 내게 바뀔 때 | `scripts/ipc_vlm.py:957` `stop_qos`가 `TRANSIENT_LOCAL`이다. 12/16 제어 구현은 `RELIABLE·TRANSIENT_LOCAL`(상태 안내 설정 주석)이라 지금은 맞는다. VOLATILE로 바꾸면 두 경우 다 받는다(10Hz라 마지막 값 보관이 필요 없음). 한 줄 |
| — | 다리 노드 영상 | 바꿀 것 없음. VLM은 BEST_EFFORT로 받고 다리 노드는 RELIABLE로 낸다(맞음) |
| — | 젯슨 | IPC VLM이 젯슨 192.168.0.26으로 보내는 것은 `ipc_peer`/`peer:=`. 젯슨 쪽 설정(`jetson_peer`가 IPC 주소인지)은 젯슨 담당 확인 사항(README.txt:72). 이번에 젯슨은 건드리지 않음 |
