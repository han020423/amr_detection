# 화면 표시 방식: 한글 이름만 (2026-12-21)

사용자 요청(12/21): 실제 화면에는 한글 이름만, 이름 있는 물체만 상자. 예전 표시는 옵션으로 남김.

## 설정

| 파라미터 | 기본값 | 뜻 |
|---|---|---|
| `display_style` | `names_ko` | `names_ko` = 이름 있는 물체만 상자 + 한글 이름 / `detail` = 예전 그대로 |
| `display_font_path` | `""` | 비우면 나눔고딕 → Noto Sans CJK → `fc-list :lang=ko` 순서로 찾음 |
| `display_font_size` | `20` | 글자 크기(화소) |

launch에서 바꾸기: `ros2 launch amr_vision vision.launch.py show_window:=true display_style:=detail`
적용 범위: 화면 창(show_window), 확인용 영상 토픽 `/amr/vision/image_annotated`, 창에서 S 키로 저장하는 화면 사진.
기록(record_enable)은 원본 RGB·깊이만 저장하므로 바뀌지 않는다.

## 화면에 그리는 것 목록과 바뀐 점

| 그리는 것 | 코드 위치 | names_ko(새 기본) | detail(예전) |
|---|---|---|---|
| YOLO 상자 글씨(종류·ID·신뢰도·`Z~` 거리·near/obs) | legacy_core.draw_frame, node.publish_image | 상자 + 한글 이름만 | 그대로 |
| YOLO 거리 표본 칸(흰 사각형)·지나온 선 | legacy_core.draw_frame, node.publish_image | 안 그림 | 그대로 |
| 3D 분할: 물체 점 색칠·3D 상자·글씨 | preview.draw_segments | 이름 있는 물체만, 글씨는 한글 이름 | 그대로 |
| 이름 없는 깊이 장애물 상자(`obstacle 0.96m`) | node.draw_scene, preview | 안 그림(점 색칠도 안 함) | 그대로 |
| 벽 상자(`WALL 2.0m`) | node.draw_scene | 안 그림 | 그대로 |
| 등록 이름(`registered:our_amr 0.70 4.0m`) | node.draw_scene, preview | 상자 + 한글 이름(보라) | 그대로 |

### 그대로 남는 것(상자가 아닌 겹쳐 그리기, 정할 것)

- 위쪽 상태 줄(영어): `person WBF | Device:intel:cpu | viewFPS | infer+track+Z ms | BoT-SORT`
- 경고 글씨(영어): `STALE - no fresh result`, `SCENE STALE - YOLO only`, `OLD FRAME - not published`
- 가운데 흰 십자 + `Center Z~4.82m (not object)`(왼쪽), `Aligned depth 0.3-20m | black=invalid`(오른쪽)
- 바닥 칠하기(초록), 벽 칠하기(파랑) — 화소를 칠하는 것이라 상자 아님
- 오른쪽 절반 깊이 색 영상(화면이 RGB+깊이 두 칸)
- 창 제목(영어) `Gemini 335L | ROS2 YOLO + Depth + BoT-SORT | D:overlay S:save Q:quit`
- 바닥 선·접지 거리 선: main에는 없음(브랜치 `claude/floor-lines-laptop`에만 있음, 이번 변경과 무관)

## 한글 이름 표(상태 안내 노드와 같음)

상태 안내: 이름 → `facts6.NAMES` → `ko.WHAT_KO`, 표에 없으면 '물건'(브랜치 `claude/voice-status-ko-20261214`). 같은 표를 `amr_vision/display.py`에 옮김. AMR만 화면 전용 표 `SCREEN_KO`로 "AMR".

| 화면 원래 이름 | 한글 |
|---|---|
| person | 사람 |
| cart | 카트 |
| forklift | 지게차 |
| palletjack | 핸드 파렛트 |
| AMR, registered:our_amr | AMR (12/21 사용자: "다른 AMR" 대신. 화면만, 음성은 "다른 AMR" 그대로) |
| registered:kiosk | 키오스크 |
| registered:black_chair | 검은 의자 |
| registered:chair/box/pallet/desk/table/rack/door | 의자/상자/파렛트/책상/탁자/선반/문 |
| 표에 없는 등록 이름 | 물건 |

YOLO 물체에 등록 이름이 붙으면(Jetson t<n> 이름 힌트) 등록 이름을 보라색으로 쓴다(VLM 화면 11/20 규칙과 같음).

## 글꼴·Pillow

- 개발 PC WSL Ubuntu-24.04: `fonts-noto-cjk` 설치됨 → `/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc`(Noto Sans CJK KR 면) 자동 선택. 나눔 글꼴 없음. Pillow 12.3.0(`~/.local`, ultralytics가 같이 설치).
- WSL `Ubuntu`(기본 배포판): 한글 글꼴·Pillow 없음(amr 실행 환경 아님).
- IPC: 접속하지 않음(제어팀 사용 중). Ubuntu 24.04 데스크톱 설치면 보통 `fonts-noto-cjk`가 기본으로 깔려 있다. Pillow는 ultralytics 의존성이라 amr 실행 환경에 이미 있어야 한다. 확인 명령:
  - `fc-list :lang=ko family | head`
  - `python3 -c "import PIL; print(PIL.__version__)"` (amr_vision을 실행하는 파이썬으로)
  - 실행 중이면 `/amr/vision/status`의 `display_font` 값(글꼴 경로 또는 문제 문장)
- 글꼴이 없으면: 노드는 멈추지 않고 경고 한 번 + 영어 이름(신뢰도·거리 없이)으로 그림. 설치가 필요하면 `sudo apt install fonts-noto-cjk`(Ubuntu 공식 저장소, 받는 크기 61MB·설치 91MB) 또는 `fonts-nanum`(받는 크기 10MB·설치 33MB) — 설치는 사용자 확인 후.

## 처리 시간(개발 PC WSL, `render_compare.py`, 기록 20261026_145614 두 장 × 60번)

| 한 장 그리기(update_preview) | 중앙값 | 90% |
|---|---|---|
| 3D 분할 names_ko | 5.60ms | 7.73ms |
| 3D 분할 detail | 6.50ms | 6.93ms |
| 2D names_ko | 4.74ms | 5.33ms |
| 2D detail | 4.96ms | 5.38ms |

| 글씨 하나 | 시간 |
|---|---|
| 한글 이름 처음(글자 모양 만들기) | 0.45ms(이름마다 한 번) |
| 한글 이름 두 번째부터(기억한 모양 덮기) | 0.023ms |
| 예전 영어 putText 한 줄 | 0.014ms |

- 화면 창은 ROS 주 스레드에서 그리므로 YOLO 스레드와 따로다. 그리는 것이 줄어 names_ko가 중앙값으로는 빠르다(3D 분할 90%값은 names_ko가 0.8ms 느림, 같은 장 반복이라 흔들림 범위).
- YOLO 스레드에서 그리는 곳은 확인용 영상 토픽(구독자가 있을 때만)뿐이고, 물체당 약 0.02ms 늘어난다(처음 보는 이름만 약 0.5ms 한 번). 12/21 AMR 이름 바꾼 뒤 다시 잰 값.

## 같은 상자를 다른 곳에서 그리는 곳(VLM 저장소, 고치지 않음)

- VLM IPC 화면: `C:\Users\RND-001\prj\vlm\scripts\ipc_vlm.py` 1574줄 `ipc_view.render_scene(...)` → `src/ipc_view.py`
  (`amr_label` 115줄 = amr preview.entry_label 복사본, `overlay` 145줄, `overlay3d` 181줄, `render_scene` 374줄, 한글 표 `KOREAN` 19줄은 사람·장애물만).
- ACS 이벤트 사진: 같은 파일 608줄 `event_picture` → 632줄 `ipc_view.render_scene(...)`(화면과 같은 그림) + `src/situation.py` 161줄 `draw_marks`(번호 상자).
  `scripts/event_forwarder.py`가 `image_png_b64`로 ACS에 보냄.
- 즉 VLM 화면·ACS 사진에는 여전히 영어·점수·거리 글씨가 나온다. 맞추려면 VLM 저장소 작업이 따로 필요.

## 그림

- `*_before_after.jpg`: 위 = 예전(detail), 아래 = 새 기본(names_ko). 기본 화면(3D 분할).
- `*_2d_detail.jpg`, `*_2d_names_ko.jpg`: O 키 2D 사각형 화면.
