# 다리 노드 주행 카메라 토픽 입력(source:=driving_topics) — 2026-12-29

주행 카메라 프로그램(주행 저장소 joeun72653-sketch/hana-amr-lift develop 8c84fa1, `integrations/base_runtime/depth_camera.py`)이
내는 원본 토픽을 다리 노드가 받아, 객체탐지·VLM이 지금과 같은 모양의 영상을 `/ai/camera/*`로 받게 했다.
주행 카메라 프로그램은 고치지 않았다. 브랜치 `claude/driving-camera-20261229`(43fa2f7에서). 시험은 개발 PC WSL에서만 했다.
**이번 작업에서 IPC(192.168.0.250)에는 접속하지 않았다**(ssh·8091 /info·파일 복사 모두 안 함).

## 요약

| 항목 | 결과 |
|---|---|
| 주기 | 15.0Hz 그대로(가짜 주행 카메라 15Hz) |
| 빠진 장 | 0(받은 컬러 = 짝 = 발행, 30초) |
| 네 토픽 시각 일치·객체탐지 입력 검사 | 100%, 40/40 |
| 깊이 시점 맞추기(원본 녹화와 비교) | 원본 깊이의 98~100%가 남고 거리 차이 0mm |
| 시점 맞추기 시간 | numba 1.4ms / numpy 29ms(한 장) |
| 다리 노드 CPU(코어 1개 기준) | numba 12% / numpy 53% |
| 받는 쪽 지연(컬러 시각 → 받음) | numba 평균 13.7ms(가짜 카메라가 깊이를 8ms 늦게 내는 것 포함) / numpy 42.8ms |
| 깊이 끊김 | 1초 뒤 "새 영상 없음", 2초 뒤 토픽별 경고 + 상태 토픽 WARN, 다시 오면 바로 회복 |
| 객체탐지 붙이기 | detections 9.93Hz, 모두 물체 있음(사람·지게차·카트) |
| 단위 시험 | 다리 노드 100 통과·1 건너뜀(numba 없을 때), numba로 52 통과, 묶음 실행 7, 저장소 객체탐지 69 |

## 1. 만든 것

| 파일 | 내용 |
|---|---|
| `amr_camera_bridge/register.py` | 깊이 시점 맞추기(numpy, numba 있으면 numba), 보정값 파일 읽기, 시각 짝 맞추기. ROS 없음 |
| `amr_camera_bridge/driving.py` | 주행 토픽 4개 받기 → 짝 → 시점 맞추기 → 기존 `publish()`로 발행. 끊김 알림, 상태 토픽 `/ai/camera/status` |
| `amr_camera_bridge/dds.py` | 다리 노드만 쓰는 Fast DDS 설정(받는 버퍼 4MB, lo 참가자 포트, 공유 메모리 16MB) |
| `amr_camera_bridge/node.py` | `source:=driving_topics` 추가. 출력은 `/ai/camera/*`, `/camera/` 아래로 내려 하면 켤 때 오류 |
| `launch/camera_bridge.launch.py` | `source:=driving_topics`일 때 위 설정 파일을 켤 때 만듦. 인자 `calibration_file`, `use_numba`, `domain_id` |
| `tools/save_amr02_calibration.py` | AMR-02: 8091 `/info`의 컬러 내부값·왜곡을 보정값 파일로(IPC에서 사용자가 실행) |
| `tools/read_orbbec_calibration.py` | AMR-01: 카메라 프로그램을 끈 상태에서 pyorbbecsdk로 컬러 내부값·왜곡·깊이→컬러 위치를 읽어 파일로(사용자가 실행) |
| `config/calibration/amr01_driving_repo_8c84fa1.json` | 주행 저장소 보정 파일 사본(참고용. 어느 카메라 값인지 안 적혀 있어 AMR-01에서 다시 뽑아야 함) |
| `tools/fake_driving_camera.py` | 가짜 주행 카메라(Cyclone): 녹화를 깊이 렌즈 시점 32FC1 m로 되돌려 같은 이름·형식·QoS로 15Hz |
| `tools/driving_check.py` | 출력 확인: 주기·간격·시각 일치·입력 검사·원본과 비교·상태 토픽·detections |
| `amr_vision/launch/vision.launch.py` | 인자 `camera_prefix` 하나 추가(VLM과 같은 뜻). 객체탐지 코드는 그대로 |
| `amr_ai_bringup` | `camera:=control\|driving`, `domain:=61`, `camera_rotate_deg`, `calibration_file`. `ai_env.bash`가 `AI_ROS_DOMAIN_ID`를 씀 |

## 2. 동작

| 단계 | 내용 |
|---|---|
| 받기 | `/camera/color/image_raw/compressed`, `/camera/depth/image_raw`(32FC1 m, NaN), `/camera/registered_color/camera_info`(깊이 내부값), `/camera/color/camera_info`(있으면). BEST_EFFORT, KEEP_LAST 5 |
| 짝 | 컬러마다 시각이 가장 가까운 깊이. 30ms 넘게 차이 나면 그 컬러는 버림. 받은 깊이 중 가장 늦은 것이 컬러 시각보다 늦거나, 깊이 주기의 반(약 33ms) 안쪽으로 앞서면 바로 정함. 아니면 다음 깊이를 최대 0.15초 기다림 |
| 깊이 | NaN·0 버림 → 깊이 내부값으로 3D(깊이 왜곡이 있으면 펴서) → 깊이→컬러 회전·위치만큼 옮김 → 컬러 내부값·왜곡(rational 8개)으로 컬러 화면에 찍음 → 겹치면 가까운 점 → 1픽셀 빈 칸 메움(양옆 또는 위아래가 있고 차이가 작은 쪽의 5% 안일 때만, 물체 가장자리는 안 메움) → mm uint16 |
| 내기 | 컬러 rgb8·깊이 16UC1(mm)·camera_info 둘(컬러 내부값·왜곡). 넷 다 컬러 시각, `camera_color_optical_frame`. `rotate_deg:=180`이면 시점 맞춘 뒤 컬러·깊이·내부값을 같이 돌림 |
| 보정값 순서 | 컬러 내부값·왜곡: `/camera/color/camera_info`가 5초 안에 왔으면 그것 → 아니면 보정값 파일(기본 `~/.config/amr_camera_bridge/camera_calibration.json`) → 둘 다 없으면 내지 않고 오류·상태 ERROR. 깊이→컬러 위치: 파일에 있으면 그것, 없으면 모델 공통값(x −23.8mm, 회전 없음) |
| 끊김 | 컬러·깊이·깊이 내부값 중 하나라도 2초(`input_timeout_s`) 안 오면 바로 경고 + 상태 토픽 WARN(어느 토픽인지). 발행이 1초 멈추면 기존 "새 영상 없음" 경고도 같이 |
| 통신 | 다리 노드만 쓰는 Fast DDS 설정. 받는 버퍼 4MB, 127.0.0.1 참가자 포트(인덱스 0~120)를 처음 찾을 곳으로, 공유 메모리 16MB(객체탐지·VLM로는 공유 메모리). VLM xml은 안 고침. `net.core.rmem_max`가 1MB보다 작으면 켤 때 경고 |

묶음 실행: `camera:=driving`이면 다리 노드 `source:=driving_topics domain_id:=<domain> rotate_deg:=<camera_rotate_deg>`,
객체탐지 `camera_prefix:=/ai/camera`, VLM `camera_prefix:=/ai/camera`(+ 도메인이 61이 아니면 `domain_id:=`).
상태 안내도 도메인이 61이 아니면 `domain_id:=`. `camera:=control`·`domain:=61`이면 명령이 전과 똑같다.

## 3. 시험 결과(개발 PC WSL, 격리 통신)

방법: WSL `unshare -rn`(자기 lo만 있는 통신, IPC·젯슨과 안 섞임), 도메인 31.
가짜 주행 카메라는 Cyclone(주행 `slam-cyclonedds.xml`, lo 전용)으로 낸다. 다리 노드는 `ros2 launch`로 켜고, launch가 Fast DDS 설정을 만든다.
확인 도구·객체탐지는 VLM과 같은 모양의 Fast DDS(받는 버퍼 기본값 + 공유 메모리 16MB)로 받는다. 다리 노드 CPU는 /proc로 쟀다.
가짜 카메라는 녹화(컬러에 정렬된 깊이)를 깊이 렌즈 시점으로 되돌려 낸다. 깊이 시각은 컬러보다 3ms 앞서고, 컬러를 낸 뒤 8ms 지나서 깊이를 낸다.
보정값은 AMR-01 공장 보정의 깊이 내부값·위치 차이와 녹화의 컬러 내부값(왜곡 0)을 쓴다.

| 시험 | 조건 | 컬러 주기 | 간격 최대 | 빠진 장 | 시각 일치·입력 검사 | 원본 깊이 남음 / 거리 차이 | 시점 맞추기 | 다리 노드 CPU | 받는 쪽 지연 평균 |
|---|---|---|---|---|---|---|---|---|---|
| R1 | numba, 30초 | 15.0Hz | 68ms | 0(515/515) | 100% / 40/40 | 98% / 0mm | 1.37ms | 11.9% | 13.7ms |
| R2 | numpy, 30초 | 15.0Hz | 79ms | 0(522/522) | 100% / 39/40 | 98% / 0mm | 29.3ms | 52.6% | 42.8ms |
| R3 | 뒤집힌 장착(AMR-01 흉내) + `rotate_deg:=180`, 20초 | 15.0Hz | 69ms | 0 | 100% / 40/40 | 100% / 0mm(돌린 뒤 원본과 비교) | 1.45ms | 12.4% | 14.0ms |
| R4 | 10초부터 깊이 4초 끊김, 25초 | 12.3Hz | 4.07초(끊긴 동안) | 끊긴 동안 컬러 60장 버림 | 100% / 40/40 | 98% / 0mm | 1.46ms | 11.1% | 14.1ms |
| R5 | 객체탐지 붙임(사람 녹화), 40초 | 15.0Hz | 77ms | 0(669/669) | 100% / 40/40 | 100% / 0mm | 0.64ms | 10.2% | 12.7ms |

- 출력 유효 깊이 비율은 R1 86%(원본 84%)로, 1픽셀 빈 칸을 메워 원본보다 조금 많다. R5 녹화는 원본이 16%뿐이다
- 거리 차이 0mm는 가짜 카메라가 같은 식을 거꾸로 쓴 결과라, 계산이 서로 맞는다는 뜻이다. 실제 카메라 보정값이 맞는지는 실물로만 확인된다(4절)
- 받는 쪽 지연에는 가짜 카메라가 깊이를 8ms 늦게 내는 시간이 들어 있다. 다리 노드 안 처리(짝 정한 뒤 → 발행)는 numba 약 4~5ms다. 다리 노드 로그의 "받기→발행" 12.5ms는 컬러를 받은 때부터 잰 값이라 깊이 기다림이 포함된다
- R2 입력 검사 1건 실패("오래되거나 미래 시각")는 numpy가 느려 받는 쪽 나이가 늘고, 그 순간 WSL 시스템 시계가 튄 것으로 보인다(12/21에도 봄)
- R4 끊김 순서: 1.0초 "새 영상이 1.0초째 없음 … 깊이 1.1초 전" → 2.0초 "주행 카메라 깊이 토픽 2.0초째 안 옴", "깊이 내부값 토픽 2.0초째 안 옴" + 상태 WARN "안 오는 토픽: 깊이, 깊이 내부값" → 다시 오자 "다시 들어옴", "영상 다시 들어옴(4.3초 끊겼음)". 끊긴 동안 컬러는 "깊이 없음" 46 + "시각 차 넘음" 14로 버림(끊긴 직후 1초 안은 남은 옛 깊이와 비교해서 시각 차로 셈)
- R5 객체탐지(`vision.launch.py camera_prefix:=/ai/camera`, 리프트형 `vision.yaml`, OpenVINO INT8+WBF): detections 379건 9.93Hz, 모두 물체 있음. 이름 수 person 675, forklift 194, cart 190. 컬러 시각 → detections 받음 평균 99ms

단위 시험(새로 넣은 것)

| 묶음 | 본 것 |
|---|---|
| `test_register.py` | 가짜 평면(2m)·상자(1m)에서 거리와 위치(상자 끝 1.5픽셀 안, 위치 차이를 빼면 8.7픽셀 밀림), 컬러 왜곡 자리가 cv2.projectPoints와 같음, NaN·0·빈 장, 1픽셀 빈 칸 규칙, numpy와 numba 결과 같음, 깊이 왜곡 펴기, 깊이 메시지(32FC1·빅엔디언·step 여백·16UC1), 보정값 파일(주행 형식·위치 차이 없음·잘못된 값), 짝 맞추기(가장 가까운 것·30ms 경계·늦은 깊이 기다림·앞선 깊이 바로·옛 깊이·쌓임 한도), 보정값 도구 2개(가짜 /info, 가짜 SDK) |
| `test_node.py`(추가 7) | 출력 토픽 이름, 넷 다 컬러 시각(ns 그대로)·frame, 깊이 값·K·D, 30ms 넘으면 버림, 180° 회전(깊이·컬러·K), 컬러 camera_info 토픽이 파일보다 먼저, 보정값 없으면 안 냄, 토픽 끊김 → 바로 상태 WARN, `/camera/` 출력 거부 |
| `test_dds.py` | 받는 버퍼 1MB 이상, lo만, 공유 메모리, 도메인별 포트 121개, 주소 목록 없음 |
| `test_plan.py`(추가 3) | `camera:=driving domain:=31`의 다리 노드·객체탐지·VLM·상태 안내 명령, 기본 명령은 그대로, 잘못된 값 거부, `ai_env.bash`가 `AI_ROS_DOMAIN_ID`를 씀 |

시험 중 고친 것

| 증상 | 원인 | 고침 |
|---|---|---|
| numba 결과가 numpy와 4% 픽셀에서 다름 | numba에서 `int(uint16)`이 부호 없는 채로 남아, 빈 칸 양옆 값의 뺄셈이 넘침 → 양옆이 같을 때만 메워짐 | `np.int64`로. 양옆이 조금 다른 경우를 시험에 넣음 |
| 깊이가 컬러보다 조금 먼저 찍히면 다음 깊이(66ms 뒤)까지 기다림 | 짝 규칙이 "컬러보다 늦은 깊이가 와야 정함" | 깊이 주기의 반 안쪽이면 다음 깊이가 더 가까울 수 없으므로 바로 정함 |
| 출력 시각이 컬러 시각과 수백 ns 다름 | 초(실수)로 바꿨다 되돌림 | 컬러 header 시각을 그대로 냄 |
| numba가 시스템 python에서 import 실패 | 시스템 `coverage`(옛 판)와 numba 0.68이 안 맞음(AttributeError) | numba를 불러올 때 어떤 오류든 numpy로 넘어감. IPC에서도 같은 일이 날 수 있음 |

## 4. 확인 못 한 것·한계

- 실제 주행 카메라, IPC, 젯슨: 안 해 봄. 가짜 카메라와 격리 통신에서만 시험했다
- VLM이 `/ai/camera/*`를 받는 것: VLM 저장소(641f4f4)는 안 고쳤고 이번에 돌리지 않았다. 묶음 실행이 넘기는 인자(`camera_prefix`, `domain_id`)만 시험으로 확인했다
- numba: 개발 PC는 다른 가상환경(~/tts_eval)의 numba 0.68.1을 시험 때만 연결해 썼다(새로 받지 않음). IPC에 numba가 있는지는 모른다. 없으면 numpy로 돌고 CPU는 코어 1개의 약 53%다(개발 PC 기준, IPC는 더 느릴 수 있음)
- IPC `net.core.rmem_max`: 모름. 1MB보다 작으면 깊이가 거의 다 빠지므로 sysctl로 올려야 한다(다리 노드가 켤 때 경고)
- 보정값: AMR-02 컬러 값은 8091 `/info`에서 뽑는다(도구만 만듦, 실행은 사용자). AMR-02에는 깊이→컬러 위치 값이 없어 모델 공통값(−23.8mm)을 쓴다. AMR-01은 카메라 프로그램을 끄고 `read_orbbec_calibration.py`로 뽑아야 한다. 저장소의 AMR-01 사본은 어느 카메라 값인지 모른다
- 컬러 왜곡이 있는 시점 맞추기는 단위 시험(cv2.projectPoints와 같은 자리)으로만 봤고, 실제 영상으로는 안 봤다

## 5. 실행 방법

```bash
# 개발 PC 시험(격리 통신): experiments/camera_bridge/results_20261229_driving/run_driving.sh 참고
python3 -m pytest -q ros_ws/src/amr_camera_bridge/test ros_ws/src/amr_ai_bringup/test
```

```bash
# AMR-01(나중에, 설치 후): 보정값 뽑기(주행 카메라 프로그램을 끈 상태) → AI 켜기
python3 tools/read_orbbec_calibration.py --robot AMR-01
ros2 launch amr_ai_bringup amr02_ai.launch.py camera:=driving domain:=31 camera_rotate_deg:=180
#   (묶음 실행의 기체 번호·IPC 주소·젯슨 주소 기본값은 AMR-02 것이라 AMR-01에서는 serial·ipc_addr·jetson도 줘야 함)
# AMR-02(나중에): 제어 카메라 프로그램이 켜져 있을 때 보정값 저장 → 주행 카메라로 바꾼 뒤
python3 tools/save_amr02_calibration.py
ros2 launch amr_ai_bringup amr02_ai.launch.py camera:=driving
```

결과 원본: `results_20261229_driving/`(R1~R5 json·CPU·다리 노드 로그, 가짜 보정값, 만들어진 Fast DDS 설정, 시험 스크립트).

## AMR-02 실제 카메라 시험 (12/29 오후, 사용자 "저거 가져와서 테스트해보는건어떰")

- 주행 카메라 노드: 주행 저장소(hana-amr-lift develop 8c84fa1)의 `integrations/base_runtime/depth_camera.py`·`src/amr_manual_mapping/orbbec_depth_filter.py`를 고치지 않고 IPC `~/ai_test/driving_camera/`에 복사해 실행(도메인 61, Cyclone, LOCALHOST). 시험 중 제어 카메라 프로그램은 꺼 둠(카메라는 한 프로그램만 열 수 있음), 로봇은 세워 둠.
- AI: 설치판 bca7643(이 브랜치) + IPC VLM 641f4f4, `ros2 launch amr_ai_bringup amr02_ai.launch.py camera:=driving record:=true vlm_record:=true tts:=false`. 젯슨 VLM·LLM(c6b3b82) 켬. IPC에 numba 0.60.0 설치.
- 보정값: 카메라가 비었을 때 `read_orbbec_calibration.py --robot AMR-02`로 읽음. Gemini 335L CP28563000F5, 컬러 fx 369.07 fy 368.93 cx 321.42 cy 239.09, 깊이→컬러 [-23.66, 0.08, 0.09] mm(주행 저장소 보정 파일 fx 367.0과 다름 → 카메라마다 값이 다름).

알게 된 것
- AMR-02 카메라 펌웨어 1.4.60: FalsePositiveFilter가 없어 필터 3단계만 적용(AMR-01 명세는 1.8.10, 4단계).
- IPC SDK는 pyorbbecsdk2 2.1.3(내부 2.10.6). ROS를 불러오면 /opt/ros/jazzy/lib의 libOrbbecSDK 2.9.3이 먼저 잡혀 `undefined symbol`로 실패 → `LD_LIBRARY_PATH=/usr/local/lib/python3.12/dist-packages/pyorbbecsdk:...`로 실행(11/14 제어 문서와 같은 방법).
- 제어 카메라 프로그램(`~/amr_remote_client/amr_openvino_camera_depth_amr02.py`)은 12/23부터 `amr02_camera_ros_publisher.py`로 같은 원본 토픽 3개도 냄(노드 amr_orbbec_depth_only). 지금 방식(camera:=control)의 다리 노드도 `/camera/depth/image_raw`를 내므로 이름이 겹칠 수 있음(확인 안 함).
- 백그라운드로 켠 묶음 실행은 Ctrl+C(SIGINT)를 무시함(셸의 백그라운드 작업 규칙). 터미널에서 켜면 해당 없음. 끌 때는 TERM.

결과(1차 13:57~14:01은 젯슨 VLM이 꺼져 있었고 단계가 섞여 거리 판정 못 함, 아래는 2차 14:13~14:17)

| 항목 | 결과 |
|---|---|
| 주행 카메라 토픽 | 깊이·JPEG·깊이 내부값 모두 15Hz, 깊이 32FC1·camera_depth_optical_frame |
| 다리 노드 | 15Hz, 빠진 장 0, 받기→발행 평균 26ms(디코드 2ms), CPU 코어 27% |
| 객체탐지 | detections 8.7Hz, 오류 0(12/28 지금 방식 테스트는 "프레임이 너무 오래됨" 28) |
| VLM | /ai/camera에서 영상 받음, 젯슨으로 보냄, 사진 저장됨 |
| 장착값 자동 추정 | 높이 0.613m(12/24 지금 방식 0.661m) |

정면 가장 가까운 거리(객체탐지 detections, 정면 |x|<0.35m, 사용자가 둔 거리)

| 단계 | 시각 | 객체탐지 | 차이 |
|---|---|---|---|
| 의자 50cm | 14:15:51~54 | 0.53m | +3cm |
| 사람 50cm | 14:15:47~49 | 0.50m | 0 |
| 사람 100cm | 14:15:56~16:01 | 1.01~1.07m | +1~7cm |
| 의자 100cm | 14:16:02~05 | 0.91~0.94m | −6~9cm |
| 사람 150cm | 14:16:08~11 | 1.39~1.44m | −6~11cm |
| 의자 150cm | 14:16:19~24 | 1.47~1.48m | −2~3cm |
| 사람 걸어오기 | 14:16:25~43 | 1.42 → 0.28m 연속 | — |

- 객체탐지 거리는 물체의 가장 가까운 점이라 다리·팔·몸 앞쪽이 튀어나오면 줄자보다 짧게 나옴. 사용자 판단 "오차범위 안" → 지금 방식과 따로 비교하지 않음.
- 의자는 obstacle/cart로 잡힘(등록 의자와 다른 의자).
- 녹화: IPC `~/bags/amr02_ai_1229_135721`(1차), `~/bags/amr02_ai_1229_141350`(2차). 로그 `~/ai_logs/20261229_135721`, `~/ai_logs/20261229_141350`.
- 시험 뒤 주행 카메라 노드·AI는 끔. 설치판 기본값은 camera:=control(지금 방식).
