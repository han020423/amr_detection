# AMR-02 IPC AI 묶음

2026-12-21. 대상 IPC `192.168.0.250`(hana-amr-02). IPC에는 접속·설치하지 않았고, 개발 PC에서 만들고 가짜 설치로만 확인했다.

설치 방식(12/21 사용자 "A로 해"): **객체탐지는 깃으로 받는다**(10/30 결정 "실행 폴더는 깃으로 통일" — IPC 객체탐지 ws/src가 `~/Desktop/amr/amr_detection/ros_ws/src`를 가리킴). 상태 안내는 지금처럼 복사.

## 1. 들어 있는 것

브랜치 `claude/ipc-deploy-20261221-398b69` = main(f0cc63e) + 아래 3개 병합.

| 브랜치 | 커밋 | 내용 |
|---|---|---|
| claude/voice-status-ko-20261214 | 3621345 | 상태 안내(amr_status_voice 0.28.0, amr_voice_tts, amr_llm_msgs) |
| claude/camera-bridge-20261218-fbd1a1 | 0a60e28 | 새 패키지 amr_camera_bridge(다리 노드, 제어 8091 실제 구현에 맞춤) |
| claude/vision-display-ko-20261221-63a80d | 9d30126 | amr_vision 화면 한글 이름 표시(display_style 기본 names_ko) |

12-24 추가(브랜치 `claude/ai-bringup-20261224`, 521fa79에서): 새 패키지 **amr_ai_bringup** — AI 쪽 명령 7개를 `ros2 launch amr_ai_bringup amr02_ai.launch.py` 하나로(객체탐지 ws에 같이 빌드). 사용법은 `로봇_테스트_순서.md` 2절, 패키지 `README.md`.

- 충돌 없음. 세 브랜치가 바꾼 파일이 서로 하나도 겹치지 않는다(`git diff --name-only` 교집합 0). main이 상태 안내 브랜치 뒤에 고친 INSTALL_AMR.md·CONTROL_HANDOFF.md는 상태 안내 브랜치가 건드리지 않아 main 것이 그대로 들어갔다.
- 시험(WSL Ubuntu 24.04 + ROS Jazzy, 6개 패키지 colcon 빌드 뒤):

| 시험 | 결과 |
|---|---|
| amr_status_voice/test | 94 통과, 4 건너뜀(모델 필요) |
| amr_camera_bridge/test | 67 통과 |
| tests/test_amr_vision_display.py | 12 통과 |
| tests/test_vision_conveyor_yaml.py · test_robot_config.py | 1 · 5 통과 |
| tests/test_amr_vision_rag.py | 70 통과 |

## 2. 파일

| 파일 | 하는 일 |
|---|---|
| `make_bundle.sh` | 개발 PC: 커밋에서 IPC에 필요한 것만 tar.gz로(약 35MB). 커밋·브랜치는 묶음 안 `BUNDLE_INFO.txt`. 예비용 `amr_detection.bundle`(브랜치 전체 이력, 약 20MB) 포함 |
| `ipc_ai_install.sh` | IPC: `check`(읽기만) / `install` / `rollback` |
| `fake_ipc_test.sh` | 개발 PC WSL: 임시 HOME에 IPC 폴더·저장소·가짜 원격을 흉내 내고 check → install → rollback 확인 |
| `로봇_테스트_순서.md` | 설치 뒤 로봇에서 켜는 순서·통과 기준(터미널별 명령) |
| `VLM_최신화_할일.md` | VLM은 이번에 안 바꿈. 최신으로 바꾸려면 할 일 |

## 3. 쓰는 법

개발 PC(Windows Git Bash — 모델이 LFS라 git-lfs 있는 셸에서). 커밋은 브랜치 끝이어야 한다(IPC가 그 브랜치 이름으로 받음):

```bash
bash deploy/ipc_amr02/make_bundle.sh            # → dist/ipc_amr02/amr_ai_ipc_<날짜>_<커밋>.tar.gz
scp dist/ipc_amr02/amr_ai_ipc_<날짜>_<커밋>.tar.gz hana-amr-02@192.168.0.250:~/
```

IPC:

```bash
tar xzf amr_ai_ipc_<날짜>_<커밋>.tar.gz
bash amr_ai_ipc_<날짜>_<커밋>/deploy/ipc_amr02/ipc_ai_install.sh check      # 읽기만. 표 한 화면
bash amr_ai_ipc_<날짜>_<커밋>/deploy/ipc_amr02/ipc_ai_install.sh install    # AI 노드를 끈 뒤. 주행 멈춘 때 권장
bash amr_ai_ipc_<날짜>_<커밋>/deploy/ipc_amr02/ipc_ai_install.sh rollback   # 가장 최근 백업으로
```

- 받는 곳은 기본 origin(GitHub, IPC deploy key) → 안 되면 묶음 안 git bundle. 고정하려면 `AI_GIT_SOURCE=origin` 또는 `bundle`.
- 묶음 폴더는 rollback 전까지 지우지 않는다(모델을 묶음에서 채울 때 씀).

## 4. 스크립트가 하는 일

| 모드 | 내용 |
|---|---|
| check | 상태 안내 ws(src·설치 커밋 표식·빌드 방식·패키지 버전·묶음과 다른 파일 수) / 객체탐지 ws(src가 저장소를 가리키는지: src 링크 또는 패키지별 링크) / `~/Desktop/amr/amr_detection` 브랜치·커밋·커밋 안 된 변경, origin 주소·연결(`git ls-remote`)·묶음 브랜치 유무, git-lfs·`lfs.fetchexclude`, 모델 .bin 크기(포인터인지) / VLM 설치본별 기능(정지 신호로 시작·ipc.launch·통신 설정 생성 방식·가짜 ACS 도구 등, `~/.bashrc`가 쓰는 설치본) / 한글 글꼴 / Pillow / 컨베이어형 설정 / 번역·TTS 자료 / 실행 중 프로세스(제어·AI 구분) |
| install | ① 묶음 sha256 확인 ② AI 프로세스가 돌면 목록만 보여 주고 멈춤(제어는 건드리지 않음) ③ 객체탐지 ws/src가 저장소를 가리키는지 확인 ④ 저장소에 커밋 안 된 변경(추적 파일, ros_ws 안 새 파일)이 있으면 목록 보여 주고 멈춤 ⑤ 묶음 커밋 fetch(origin → 안 되면 묶음 git bundle. 작업 파일은 안 바뀜) ⑥ 백업 폴더 `~/ai_deploy_backup/<날짜_시각>/`에 예전 브랜치·커밋 기록 ⑦ `git checkout -B <묶음 브랜치> <묶음 커밋>`(LFS 내려받기는 미룸) → 객체탐지 모델이 포인터면 `git lfs pull`, 안 되면 묶음의 실제 파일(sha256 확인) ⑧ 두 ws의 build·install·log와 상태 안내 src를 백업 폴더로 옮김(지우지 않음), 패키지별 링크 구조면 없는 패키지 링크만 추가(`amr_camera_bridge`·`amr_ai_bringup`) ⑨ 상태 안내 묶음 패키지 복사 ⑩ `nice -n 19 colcon build --packages-select …`(객체탐지는 `--symlink-install`) ⑪ 설치 뒤 확인 |
| rollback | AI 프로세스·저장소 변경 확인 → 저장소를 예전 브랜치·커밋으로 checkout → 지금 build·install·log(상태 안내는 src도)를 백업 폴더 `replaced_<시각>/`로, 예전 것을 제자리로, 더한 링크 치움 → 예전 패키지만 다시 빌드. 새 브랜치는 저장소에 남겨 둠. 같은 백업으로 두 번은 안 됨 |

설치 뒤 확인 항목: 상태 안내 설정 `voice.ko_split`·`voice.start_after_turn`·`voice.skip_if_stop_signal`·`map_profile`=true, `lift_present`=false / 저장소가 묶음 브랜치·커밋, 추적 파일 변경 없음, 모델 실제 파일 / 객체탐지 `display_style`=names_ko(두 설정 파일), launch의 display_style 인자, symlink 설치 / 다리 노드 실행 파일·launch / AI 묶음 실행 launch·ai_env.bash / import(객체탐지·다리·상태 안내·음성) / 한글 글꼴 / Pillow / 자동 설정 선택이 vision_conveyor.yaml.

지키는 것:
- sudo 안 씀. 글꼴·Pillow가 없으면 `sudo apt install fonts-nanum` / `python3-pil` 명령만 보여 줌
- 제어(`~/amr_remote_client`, `~/hana-amr-project` 등)·제어 프로세스·VLM·젯슨·`~/.bashrc`·`~/ai_status_voice`(번역·TTS 모델)는 안 건드림
- 저장소에 커밋 안 된 변경이 있으면 덮어쓰지 않고 멈춤. 원격 접속은 묻지 않음(`BatchMode`, 비밀번호 창 없음)
- checkout 때 LFS를 내려받지 않으므로, 이번에 바뀐 LFS 파일 하나(`models/quickmt_en_ko_voice_ft3_20261214/model.bin`, 번역 모델)는 저장소에 포인터로 남는다. IPC 상태 안내는 `~/ai_status_voice/models`의 것을 쓰므로 영향 없음

## 5. 가짜 설치 확인(개발 PC WSL)

`fake_ipc_test.sh`: 임시 HOME에 예전 상태를 만든다 — 객체탐지 = amr_detection d744966(11/25)을 깃 저장소로 + ws, 상태 안내 = ce607fe 복사 빌드, VLM = 6bfa39b, 가짜 제어 파일·제어 프로세스, 가짜 원격 = 묶음 git bundle로 만든 로컬 bare 저장소.
WSL git에는 git-lfs가 없어 저장소 설정에만 LFS clean 필터를 흉내 냈다 → checkout 뒤 모델이 포인터로 풀리고 "묶음 파일로 채움" 길을 시험(실제 IPC는 git lfs pull이 먼저).
두 형태로 각각 돌렸다: 패키지별 링크 + origin에서 받기 / src 링크 + origin 끊김 → 묶음 git bundle로 받기.

| 확인 | 패키지 링크·origin | src 링크·bundle |
|---|---|---|
| check: 제어/AI 구분, ws가 저장소를 가리킴, 원격 연결 여부, VLM 기능, 아무것도 안 바꿈 | ○ | ○ |
| install: AI 노드 실행 중 → 거부 | ○ | ○ |
| install: 저장소에 고친 파일 → 거부, 파일·커밋 그대로 | ○ | ○ |
| install 성공(확인 ✗ 0개), 받은 곳 맞음, 저장소 = 묶음 브랜치·커밋·깨끗, 모델 실제 파일 | ○ | ○ |
| ws/src 링크 구조 그대로(패키지별이면 다리 노드 링크만 더함), symlink 설치가 저장소를 가리킴, 백업 META에 예전 커밋 | ○ | ○ |
| 제어·VLM·모델·bashrc 그대로, check(설치 뒤) 묶음과 같음 | ○ | ○ |
| rollback: 저장소 예전 브랜치·커밋·깨끗, src 링크 원래대로, 예전 것 빌드·import, 다리 노드 없어짐, 새 설치본 보존, 두 번 거부, 제어 프로세스 살아 있음 | ○ | ○ |
| 합계 | 27/27 | 27/27 |

- 개발 PC 이름이 hana-amr-02가 아니라 시험에서는 `AMR_ROBOT=conveyor`로 IPC처럼 고르게 했다.
- 실제 IPC에서 확인 못 한 것: origin(deploy key)·git-lfs 실제 동작, 객체탐지 ws/src의 실제 모양, VLM 설치본 버전, 글꼴·Pillow 유무 → 먼저 `check`로 본다.
