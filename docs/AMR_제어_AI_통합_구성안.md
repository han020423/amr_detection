# AMR 제어 + AI(객체탐지·VLM) 통합 구성안

2026-11-25 초안. 대상은 컨베이어형 IPC `192.168.0.250`(`hana-amr-02`).
제어 코드는 읽기만 했고 이 구성으로 돌려 본 적은 없다.

## 1. 요약

- 카메라는 AI 쪽 카메라 노드가 연다. 제어와 AI는 토픽으로 받는다.
- 제어에서 고치는 것은 카메라 프로그램(토픽 구독으로 변경, YOLO 빼기)과 정지 완료 토픽 2개 추가다.
- 객체탐지는 AI에서만 한다.
- 정지는 제어가 정하고 AI는 정지 명령을 내지 않는다. 카메라 노드가 꺼지면 막힘으로 처리되어 전진하지 못한다.
- 정지 판단, 모터, 라이다, ACS 연결은 바꾸지 않는다.
- 제어 카메라 프로그램만 Fast DDS로 켠다. 나머지 제어는 CycloneDDS를 그대로 쓴다.

## 2. 통신(DDS)

2026-11-25 개발 PC 시험 결과다.

| | 작은 신호 | 카메라 영상(0.6~0.9MB) |
|---|---|---|
| Fast DDS끼리 | 됨 | 됨(30Hz) |
| Fast DDS와 CycloneDDS 사이 | 됨(20~31Hz) | 안 됨 |

제어에서 영상을 받는 프로그램은 카메라 프로그램뿐이라 이것만 Fast DDS로 켠다.
막힘 신호는 크기가 작아 CycloneDDS로 도는 나머지 제어에 전달된다.

2026-11-25 IPC 시험. 제어가 켜진 상태에서 시험용 토픽과 도메인 77로 했다. 실제 카메라와 제어 프로그램은 쓰지 않았고, 신호는 20Hz로 8~12초 쟀다.

| 보내는 쪽 | 받는 쪽 | 결과 | 가장 긴 간격 |
|---|---|---|---|
| Fast DDS, AI 설정 파일 없음 | CycloneDDS | 20Hz | 0.054초 |
| CycloneDDS | Fast DDS, AI 설정 파일 없음 | 20Hz | 0.052초 |
| Fast DDS, AI 설정 파일 사용 | CycloneDDS | 0 | - |
| CycloneDDS | Fast DDS, AI 설정 파일 사용 | 0 | - |
| Fast DDS, AI 설정에서 주소 제한만 뺌 | CycloneDDS | 21Hz | 0.054초 |
| CycloneDDS | Fast DDS, AI 설정에서 주소 제한만 뺌 | 20Hz | 0.055초 |

가짜 영상(컬러·깊이 640×480, 30Hz)을 받으면서 막힘 신호를 내게 한 시험이다. 영상을 보내는 쪽은 AI 설정 파일을 썼다.

| 제어 카메라 프로그램 역할 | 영상 수신 | 영상 나이 평균/최대 | CycloneDDS가 받은 막힘 신호 | 가장 긴 간격 |
|---|---|---|---|---|
| AI 설정 파일 없음 | 29.4Hz | 7 / 13ms | 20Hz | 0.053초 |
| AI 설정 파일에서 주소 제한만 뺌 | 29.5Hz | 7 / 16ms | 21Hz | 0.052초 |
| AI 설정 파일 그대로 | 29.5Hz | 7 / 17ms | 0 | - |

AI 설정 파일은 `~/Desktop/amr/vlm/.cache/ros2_link/fastdds_ethernet.xml`이다. 안에 있는 주소 제한(`interfaceWhiteList`)을 빼면 신호가 간다.
제어 카메라 프로그램은 이 파일을 쓰지 않아야 한다. 정지 완료 신호를 받는 AI 프로그램도 주소 제한을 풀어야 한다.

```
                       ┌──── 카메라 노드 (AI, Fast DDS) ────┐
                       │  /camera/color·depth/image_raw,      │
                       │  camera_info  (RGB 640×480 30fps)     │
          ┌────────────┴─────────┐              ┌─────────────┴───────────┐
   [제어 카메라 프로그램]         │              │   [AI 프로그램] Fast DDS │
    Fast DDS로 켬(4.1절)          │              │   객체탐지·막힘·VLM·ACS   │
    깊이로 앞 1m 막힘(식 그대로)   │              └───────┬─────────────────┘
    8090 화면                     │                      │ /amr/vision/detections
          │ 작은 신호(Bool)        │                      ▼ (상자를 그릴 때 사용, 선택)
          ▼ DDS가 다름                │
   [나머지 제어] CycloneDDS(그대로)
    정지 결정·모터·라이다·ACS 연결
          │ 정지 완료 신호(Bool)
          └───────────────────────────────────────────▶ [AI 프로그램]이 받아 ACS 이벤트로
```

## 3. 수정 범위

| | 고치는 것 | 크기 |
|---|---|---|
| 제어 | 카메라 프로그램에서 카메라 여는 부분을 토픽 구독으로 변경(막힘 판단 식과 화면은 그대로) | 작음 |
| 제어 | 카메라 프로그램을 켜는 환경: Fast DDS로 바꾸고 AI 설정 파일은 빼기(4.1절) | 환경값 몇 줄 |
| 제어 | 정지 완료 토픽 2개를 냄 | 작음 |
| 제어 | 카메라 프로그램에서 YOLO 빼기(지금도 8090 화면에만 쓰고 정지 판단에는 안 씀). 8090 화면 내용은 협의(5절) | 작음, CPU 약 3스레드 감소 |
| AI | 카메라 노드를 로봇 방향에 맞게 켜기(`camera_rotation`) | 이미 있음 |
| AI | 로봇별 설정 자동 선택(71cm) | 개발 PC에서 완료 |
| AI | 정지 완료 신호를 받아 막힘 이벤트로 | 만들어야 함 |
| AI | 정지 완료 신호를 받는 프로그램의 Fast DDS 주소 제한 풀기 | 만들어야 함 |
| AI | ACS 기체 번호 `HA-AMR-002` | 실행 옵션 |

## 4. 카메라 노드와 신호

### 4.1 카메라 노드

Orbbec 공식 ROS 2 드라이버(`orbbec_camera`)로 Gemini 335L을 연다. 설정은 VLM 저장소 `launch/vlm.launch.py`의 `CAMERA_ARGS`에 있다.

```bash
ros2 launch vlm_bridge camera.launch.py camera_rotation:=0
```

`camera_rotation`은 카메라가 바로 달렸으면 `0`, 뒤집어 달렸으면 `180`이다. 안 쓰면 `180`이다.

| 항목 | 값 | 현재 제어 카메라 프로그램 |
|---|---|---|
| 컬러 | 640×480 30fps, RGB | 640×480 30fps, MJPG |
| 깊이 | 640×480 30fps | 640×480 30fps, Y16 |
| 정렬 | 깊이를 컬러에 맞춤(SW) | SW 정렬 |
| 컬러·깊이 시간 맞춤 | 켬(`enable_frame_sync`) | 대조하지 않음 |
| 컬러 왜곡 보정 | 켬 | 대조하지 않음 |
| 회전 | 드라이버에서 컬러·깊이·camera_info를 같이 돌림 | 막힘 판단은 돌리지 않은 깊이로 함 |
| 깊이 필터 | 시간 필터 켬, 노이즈 제거 켬(드라이버 기본값) | 대조하지 않음 |
| 점구름, IR, IMU | 끔 | - |
| 노드 이름 | `/camera/camera` | - |
| 도메인, DDS | 61, Fast DDS, `LOCALHOST` | 61, CycloneDDS |

드라이버 기본값은 개발 PC의 2.9.3에서 확인했다. IPC에 설치된 버전은 확인해야 한다.

#### 내는 토픽

| 토픽 | 형식 | 주기 | 크기 |
|---|---|---|---|
| `/camera/color/image_raw` | `rgb8` 640×480 | 30Hz | 약 0.92MB |
| `/camera/depth/image_raw` | `16UC1` 640×480, mm, 0은 값 없음 | 30Hz | 약 0.61MB |
| `/camera/color/camera_info` | CameraInfo | 30Hz | 작음 |
| `/camera/depth/camera_info` | CameraInfo | 30Hz | 작음 |

- 깊이 픽셀 (u, v)는 컬러 픽셀 (u, v)와 같은 곳이다.
- 컬러는 `rgb8`이다. OpenCV에서 쓰려면 BGR로 바꾼다.
- 카메라 내부 값(fx, fy, cx, cy)은 코드에 적지 말고 `camera_info`에서 읽는다. 카메라와 회전에 따라 달라진다.
- 구독 QoS는 `BEST_EFFORT`로 한다.
- `header.stamp`는 촬영 시각으로 쓴다(드라이버 기본값 `time_domain:=global`). 실제 값은 8절 1단계에서 확인한다.
- 영상이 오래됐는지는 받은 시각이 아니라 `header.stamp`로 확인한다(6절).

#### 제어가 받을 때 환경

```bash
unset FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=61
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
```

제어 카메라 프로그램을 켜는 터미널에만 넣는다. 나머지 제어에는 넣지 않는다.
IPC `.bashrc`가 모든 터미널에 AI 설정 파일을 넣고 있다. `unset` 줄을 빼면 막힘 신호가 나머지 제어로 가지 않는다(2절).

#### 쓸 때 주의할 점

- 카메라는 한 프로그램만 열 수 있다. 카메라 노드가 켜져 있으면 제어의 `pipeline.start()`는 실패한다. 반대도 같다.
- 회전을 잘못 넣으면 제어의 막힘 판단 영역도 바뀐다. 이 영역은 화면 높이의 30~65%라 위아래가 같지 않다. 180도 돌린 영상에서 같은 식을 쓰면 원래 영상의 35~70%를 보게 된다.
- 왜곡 보정과 깊이 필터 때문에 거리 값이 지금과 조금 다를 수 있다. 8절 4단계에서 비교한다.
- 카메라를 USB 3.x 포트에 직접 꽂는다. RGB라 MJPG보다 전송량이 많다.
- 카메라 노드는 켤 때 젯슨 주소로 가는 네트워크 경로를 찾는다. 경로가 없으면 켜지지 않는다.
- 카메라 노드가 죽었을 때 자동으로 다시 켜는 설정은 없다. 카메라 선을 다시 꽂았을 때 복구되는지는 8절 5단계에서 본다.

#### 켜진 뒤 확인

Fast DDS로 설정한 터미널에서 실행한다.

```bash
ros2 topic hz /camera/depth/image_raw
```

```bash
ros2 topic delay /camera/depth/image_raw
```

```bash
ros2 topic echo --once /camera/color/camera_info
```

`hz`는 30 근처여야 한다. `delay`는 촬영부터 받을 때까지 걸린 시간이다.

### 4.2 막힘 (제어 내부, 변경 없음)

| 토픽 | 형식 | 비고 |
|---|---|---|
| `/amr/depth_obstacle` | `Bool`, 20Hz | True면 막힘. 0.35초 동안 안 오면 막힘 처리(현재와 같음) |
| `/amr/depth_front_distance`, `/amr/depth_valid` | Float64, Bool | 그대로 |
| `/amr/lidar_*` | 그대로 | |

### 4.3 정지 완료 (제어에서 AI로, 신규)

| 토픽 | 형식 | 뜻 |
|---|---|---|
| `/amr/safety/deceleration_stopped` | `Bool` | 장애물 감속으로 실제 정지 완료 |
| `/amr/safety/emergency_stopped` | `Bool` | 긴급정지 후 실제 정지 완료 |

- 10Hz로 계속 보낸다. 정지 중이면 True, 다시 움직이면 False. QoS는 `RELIABLE`.
- 바뀔 때 한 번만 보내면 나중에 켜진 AI가 상태를 알 수 없다.
- AI는 1초 넘게 안 오면 상태를 모르는 것으로 보고 해제 알림을 보내지 않는다.

### 4.4 정지 신호를 받은 AI의 처리

| 받은 신호 | ACS로 |
|---|---|
| `deceleration_stopped` True | `blocked`(막힘) + 그 순간 사진으로 4B 설명 |
| `emergency_stopped` True | 막힘과 같은 처리, 긴급정지로 구분(방식은 ACS와 정함) |
| 둘 다 True | 긴급정지 우선 |
| False로 바뀜 | `cleared` |

AI `path_block`(앞 0.8m)은 사진을 미리 준비하는 데 쓴다. 알림은 제어의 정지 완료 신호를 받고 보낸다.

### 4.5 AI 결과 (AI에서 제어로, 선택)

| 토픽 | 형식 | 용도 |
|---|---|---|
| `/amr/vision/detections` | vision_msgs/Detection2DArray, 최대 10Hz | 8090 화면에 상자 그리기 |

### 4.6 ACS

| 누가 | 무엇 | 방법 |
|---|---|---|
| 제어 | `HAZARD_DETECTED`, 연결·명령, 8090 주소 | 웹소켓 |
| AI | 막힘·이상·해제 이벤트(사진 2장) | HTTP, flat 형식 |

같은 정지가 ACS에 두 번 보일 수 있어 묶는 기준이 필요하다(5절).

## 5. 정할 것

| 정할 것 | 제안 |
|---|---|
| 카메라 방향 | 실물 확인. 바로 달렸으면 `camera_rotation:=0` |
| 카메라 각도 | 10~15° 아래로(71cm 수평이면 앞 0.8m의 낮은 장애물을 못 봄) |
| ACS에서 정지 알림 묶기 | 제어는 상태(멈춤), AI는 설명으로 역할을 나눔 |
| 정지 완료가 False가 되는 때 | 다시 움직이기 시작할 때 |
| 8090 화면 | 제어·ACS와 협의. 영상만, AI 결과 상자를 그린 영상, 둘 다 중에서 정함. 둘 다면 주소를 나누고 지금 주소(`/stream.mjpg`)에 어느 것을 둘지도 정함 |
| 깊이 값이 너무 적을 때 | 지금은 안 막힘으로 처리됨. 의도한 동작인지 제어 담당 확인 |

## 6. 제어 카메라 프로그램 변경 예시

`pipeline.wait_for_frames(1000)`로 받던 부분을 토픽 콜백으로 바꾸고, `update_depth()`의 막힘 판단은 그대로 쓴다.
아래 코드는 촬영 시각 판단만 가상 값으로 확인했다. ROS, 카메라, 로봇에서는 시험하지 않았다.

```python
from sensor_msgs.msg import Image
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rclpy.time import Time

CLOCK_TOLERANCE_S = 0.05    # 촬영 시각이 지금보다 이만큼 넘게 앞서면 시계 이상으로 본다

# DepthPublisher.__init__ 안에 추가. 가장 최근 1장만 받아 옛 영상이 쌓이지 않게 한다
self.create_subscription(Image, '/camera/depth/image_raw', self.on_depth,
                         QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT))

def frame_age(self, msg):
    return (self.get_clock().now() - Time.from_msg(msg.header.stamp)).nanoseconds / 1e9

def on_depth(self, msg):
    age = self.frame_age(msg)
    if age > FRAME_TIMEOUT_S or age < -CLOCK_TOLERANCE_S:
        self.mark_invalid()                                # 오래됐거나 시계가 이상하면 바로 막힘
        return
    raw = np.frombuffer(msg.data, dtype=np.uint16).reshape(msg.height, msg.step // 2)[:, :msg.width]
    received = time.monotonic()
    with self.lock:                                        # RLock이라 update_depth 안에서 다시 잡아도 된다
        self.update_depth(raw.astype(np.float32) / 1000.0) # 막힘 판단 식은 그대로
        self.last_frame_at = received - max(age, 0.0)      # 받은 시각이 아니라 찍힌 시각부터 잰다
```

| 경우 | 결과 |
|---|---|
| 영상이 끊김 | 마지막 영상을 찍은 때부터 0.35초 뒤 막힘 |
| 영상이 0.35초 넘게 늦게 옴 | 바로 막힘 |
| 조금 늦게 옴(예 0.2초) | 사용하되, 그 뒤 0.15초 안에 새 영상이 없으면 막힘 |
| 촬영 시각이 0이거나 미래, PC 시계가 바뀜 | 막힘 |

- `depth_valid`도 `last_frame_at`을 쓰므로 따로 고칠 것은 없다.
- 평소 지연이 0.35초에 가까우면 막힌 것이 없어도 멈춘다. 8절 2단계에서 `age`를 잰다. 0.35초를 늘리면 정지가 늦어지므로 값은 제어 담당이 정한다.
- 회전은 카메라 노드에서 하므로 `--rotate`는 쓰지 않는다.
- 컬러(8090 화면)는 `/camera/color/image_raw`를 받아 쓴다(내용은 5절에서 협의). YOLO 모델 불러오기와 추론은 뺀다.
- `pipeline.start()` 호출은 뺀다.

## 7. CPU

| | 지금 | 이 구성 |
|---|---|---|
| 제어 카메라 프로그램 | 3.6~3.9스레드(YOLO 포함) | 1 이하로 예상(YOLO 없음) |
| 카메라 노드 | - | 0.5 |
| AI 객체탐지 | - | 약 5 |
| VLM IPC | - | 0.3 |
| 화면·원격 | 1.7 | 1.7 |
| 나머지 제어 | 0.5 | 0.5 |
| 합계 | | 약 9 / 12스레드(따로 잰 값을 더한 것) |

같이 켠 값은 6단계에서 잰다.

## 8. 시험 순서

| 단계 | 할 일 | 통과 기준 | 되돌리기 |
|---|---|---|---|
| 0 | 바퀴 띄우기, 비상정지 준비, 제어 원본 백업 | 제어 담당 확인 | - |
| 1 | AI 카메라 노드만 켜기(제어 꺼짐) | 30Hz, 영상 방향 맞음, `header.stamp`와 지금 시각의 차이가 일정하고 작음 | 노드 끄기 |
| 2 | 제어 카메라 프로그램(Fast DDS 판) 켜기 | `/amr/depth_obstacle`이 나오고 예전과 같은 거리에서 바뀜. 영상 나이(`age`) 평균·최대가 0.35초보다 충분히 작음 | 원본으로 |
| 3 | 나머지 제어(CycloneDDS) 켜기. 시험용 토픽으로는 통과(2절) | 막힘 신호 간격이 0.35초를 넘지 않음, 전진 막힘 동작 | 원본으로 |
| 4 | 막힘 거리 비교(0.5/1.0/1.5/2.0m) | 예전과 5cm 이내 | 원본으로 |
| 5 | 카메라 노드 끄기, 선 뽑기 | 0.35초 뒤 막힘(전진 금지) | - |
| 5-1 | 1초 늦은 영상 계속 보내기(촬영 시각은 원래 값), 촬영 시각을 0이나 미래로 보내기 | 영상이 와도 막힘(전진 금지). 정상 영상이 오면 풀림 | - |
| 6 | AI 객체탐지·VLM 켜기(1시간 이상) | 막힘 신호 간격과 영상 나이 최대가 안 늘고, CPU 여유 | AI 것 끄기 |
| 7 | 정지 완료 신호를 막힘 이벤트로 보내기 | 정지하면 ACS에 `blocked`, 다시 출발하면 `cleared` | AI 것 끄기 |
| 8 | 천천히 주행 | 정지·감속이 전과 같음 | AI 것 끄기 |

## 9. 위험과 대책

| 위험 | 대책 |
|---|---|
| 카메라 노드가 꺼짐 | 0.35초 뒤 막힘(현재와 같음) |
| 늦게 온 지난 영상으로 안 막혔다고 판단 | 촬영 시각 확인(6절), 최근 1장만 받기. 5-1단계에서 확인 |
| PC 시계가 바뀌어 나이를 잘못 잼 | 오래됐거나 미래 시각이면 막힘. 운전 중에는 시각을 한 번에 크게 맞추지 않음 |
| AI 프로그램이 느려져 카메라가 늦어짐 | 카메라 노드는 별도 프로세스로 실행. CPU가 부족하면 영향이 있으므로 6단계에서 확인 |
| DDS가 달라 신호가 끊김 | 끊기면 막힘. 3단계와 8단계에서 확인 |
| 제어 카메라 프로그램에 AI 설정 파일이 들어가 막힘 신호가 안 감 | 막힘으로 처리되어 전진 못 함. 실행 스크립트에서 `unset` |
| 거리 값이 달라짐(왜곡 보정·시간 필터) | 4단계 비교, 다르면 카메라 설정 조정 |
| CPU 부족 | 6단계에서 확인 |

## 10. 확인 안 된 것

| 항목 | 확인 방법 |
|---|---|
| 도메인 61에서 실제 제어 프로그램과 연결, 오래 켰을 때 신호 간격 | 3·6단계 |
| 실제 정지 완료 신호를 주소 제한 없는 AI 프로그램으로 받기, 젯슨 통신 영향 | 7단계 전 |
| 카메라 프로그램을 Fast DDS로 켰을 때 다른 제어와 문제없는지 | 8절 2~3단계 |
| 카메라를 거친 막힘 판단의 늦어짐(영상 나이 평균·최대) | 2·6단계 |
| IPC에서 `header.stamp`가 실제로 촬영 시각인지 | 1단계 |
| IPC의 `orbbec_camera` 버전, 카메라 노드 30Hz | 1단계 |
| YOLO를 뺀 제어 카메라 프로그램의 CPU | 2단계 |
