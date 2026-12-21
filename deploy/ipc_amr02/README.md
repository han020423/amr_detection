# AMR-02 IPC AI 묶음

2026-12-21. 대상 IPC `192.168.0.250`(hana-amr-02). IPC에는 접속·설치하지 않았고, 개발 PC에서 만들고 가짜 설치로만 확인했다.

## 1. 들어 있는 것

브랜치 `claude/ipc-deploy-20261221-398b69` = main(f0cc63e) + 아래 3개 병합.

| 브랜치 | 커밋 | 내용 |
|---|---|---|
| claude/voice-status-ko-20261214 | 3621345 | 상태 안내(amr_status_voice 0.28.0, amr_voice_tts, amr_llm_msgs) |
| claude/camera-bridge-20261218-fbd1a1 | 0a60e28 | 새 패키지 amr_camera_bridge(다리 노드, 제어 8091 실제 구현에 맞춤) |
| claude/vision-display-ko-20261221-63a80d | 9d30126 | amr_vision 화면 한글 이름 표시(display_style 기본 names_ko) |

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
| `make_bundle.sh` | 개발 PC: 커밋에서 IPC에 필요한 것만 tar.gz로. 커밋 번호는 묶음 안 `BUNDLE_INFO.txt` |
| `ipc_ai_install.sh` | IPC: `check`(읽기만) / `install` / `rollback` |
| `fake_ipc_test.sh` | 개발 PC WSL: 임시 HOME에 IPC 폴더를 흉내 내고 check → install → rollback 확인 |
| `로봇_테스트_순서.md` | 설치 뒤 로봇에서 켜는 순서·통과 기준(터미널별 명령) |
| `VLM_최신화_할일.md` | VLM은 이번에 안 바꿈. 최신으로 바꾸려면 할 일 |

## 3. 쓰는 법

개발 PC(Windows Git Bash — 모델이 LFS라 git-lfs 있는 셸에서):

```bash
bash deploy/ipc_amr02/make_bundle.sh            # → dist/ipc_amr02/amr_ai_ipc_<날짜>_<커밋>.tar.gz (약 17MB)
scp dist/ipc_amr02/amr_ai_ipc_<날짜>_<커밋>.tar.gz hana-amr-02@192.168.0.250:~/
```

IPC:

```bash
tar xzf amr_ai_ipc_<날짜>_<커밋>.tar.gz
bash amr_ai_ipc_<날짜>_<커밋>/deploy/ipc_amr02/ipc_ai_install.sh check      # 읽기만. 표 한 화면
bash amr_ai_ipc_<날짜>_<커밋>/deploy/ipc_amr02/ipc_ai_install.sh install    # AI 노드를 끈 뒤. 주행 멈춘 때 권장
bash amr_ai_ipc_<날짜>_<커밋>/deploy/ipc_amr02/ipc_ai_install.sh rollback   # 가장 최근 백업으로
```

묶음 폴더는 설치 뒤 지워도 된다(설치는 ws 안으로 복사함).

## 4. 스크립트가 하는 일

| 모드 | 내용 |
|---|---|
| check | 상태 안내 ws·객체탐지 ws(src 모양·링크 대상, 설치 커밋 표식, 빌드 방식, 패키지 버전, 묶음과 다른 파일 수), `~/Desktop/amr/amr_detection` 깃 상태(브랜치·커밋·더러운 파일), VLM 설치본별 기능(정지 신호로 시작·ipc.launch·통신 설정 생성 방식·가짜 ACS 도구 등, `~/.bashrc`가 쓰는 설치본 표시), 한글 글꼴(`fc-list :lang=ko`), Pillow(객체탐지 실행 파이썬), 컨베이어형 설정·자동 선택, 번역·TTS 자료, 실행 중 프로세스(제어/AI 구분) |
| install | ① 묶음 sha256 확인 ② AI 프로세스가 돌면 목록만 보여 주고 멈춤(제어는 건드리지 않음) ③ amr_detection 저장소 `ros_ws/` 안에 커밋 안 된 파일이 있으면 목록 보여 주고 멈춤 ④ `~/ai_deploy_backup/<날짜_시각>/`로 두 ws의 src·build·install·log를 옮김(지우지 않음) ⑤ 묶음 패키지를 ws/src에 복사 ⑥ `nice -n 19 colcon build --packages-select …`(빌드 방식은 예전과 같게: 상태 안내 복사, 객체탐지 symlink) ⑦ 설치 뒤 확인 |
| rollback | AI 프로세스 확인 → 지금 것을 백업 폴더 `replaced_<시각>/`로 옮기고 예전 것을 제자리로 → 예전 패키지만 다시 빌드. 같은 백업으로 두 번은 안 됨 |

설치 뒤 확인 항목: 상태 안내 설정 `voice.ko_split`·`voice.start_after_turn`·`voice.skip_if_stop_signal`·`map_profile`=true, `lift_present`=false / 객체탐지 `display_style`=names_ko(두 설정 파일), launch의 display_style 인자 / 다리 노드 실행 파일·launch / import(객체탐지·다리·상태 안내·음성) / 한글 글꼴 / Pillow / 자동 설정 선택이 vision_conveyor.yaml.

지키는 것:
- sudo 안 씀. 글꼴·Pillow가 없으면 `sudo apt install fonts-nanum` / `python3-pil` 명령만 보여 줌
- 제어(`~/amr_remote_client`, `~/hana-amr-project` 등)·제어 프로세스·VLM·젯슨·`~/.bashrc`·`~/ai_status_voice`(번역·TTS 모델)는 안 건드림
- amr_detection 저장소는 읽기만. 객체탐지 ws/src가 저장소를 가리키는 링크여도 링크만 백업으로 옮기고 새 src는 ws 안 실제 폴더로 둔다(저장소 파일은 그대로)
- 더러운 파일 확인 뒤 그래도 진행하려면 `AI_ALLOW_DIRTY=1`(저장소는 여전히 안 바꿈)

## 5. 가짜 설치 확인(개발 PC WSL)

`fake_ipc_test.sh`: 임시 HOME에 예전 상태를 만들고(객체탐지 = amr_detection d744966(11/25) 깃 저장소 + ws, 상태 안내 = ce607fe 복사 빌드, VLM = 6bfa39b, 가짜 제어 파일·제어 프로세스) 아래를 확인한다.
객체탐지 ws/src 모양 두 가지(패키지별 링크 = ros_ws/install.sh 방식, src 자체가 저장소 링크)로 각각 돌렸다.

| 확인 | 패키지별 링크 | src 링크 |
|---|---|---|
| check: 제어/AI 구분, 깃 상태, VLM 기능, 아무것도 안 바꿈 | ○ | ○ |
| install: AI 노드 실행 중 → 거부 | ○ | ○ |
| install: 저장소 더러움 → 거부, 파일 그대로 | ○ | ○ |
| install 성공, 설치 뒤 확인 ✗ 0개, 표식 커밋, 다리 노드, symlink 유지 | ○ | ○ |
| 저장소·제어·VLM·모델·bashrc 그대로, 제어 프로세스 살아 있음 | ○ | ○ |
| check(설치 뒤): 두 ws "묶음과 같음" | ○ | ○ |
| rollback: src 링크 원래대로, 예전 것 빌드·import, 다리 노드 없어짐, 새 설치본 보존, 두 번 거부 | ○ | ○ |
| 합계 | 25/25 | 25/25 |

- 개발 PC 이름이 hana-amr-02가 아니라 시험에서는 `AMR_ROBOT=conveyor`로 IPC처럼 고르게 했다.
- 실제 IPC에서 확인 못 한 것: 객체탐지 ws/src의 실제 모양, VLM 설치본 버전, 글꼴·Pillow 유무 → 먼저 `check`로 본다.
