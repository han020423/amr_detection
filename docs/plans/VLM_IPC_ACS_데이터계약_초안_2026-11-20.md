# VLM–IPC–ACS 결과 데이터 계약 — amr 쪽 (2026-11-20)

WBS 4.1.1(11/20) 산출물 중 amr_vision 쪽 내용. 완료 기준은 "기체 ID·인식 이벤트·시각·결과 필드 및 실영상 입력 준비"이다.

**ACS로 보내는 이벤트 형식(필드·예시·전송 방식·ACS와 정할 것)의 기준 문서는
`prj/vlm/reports/ACS_이벤트_필드_2026-11-18.md`이다.** 이 문서는 그 이벤트가 amr 출력의 어디에서 오는지와 amr 쪽 결정만 적는다.

## 1. 흐름

```
카메라(Gemini 335L) ─ /camera/* ─▶ amr_vision (IPC) ─ /amr/vision/* ─▶ ipc_vlm (IPC) ─ /vlm_live/* (Ethernet, domain 61) ─▶ Jetson(VLM 4B)
                                                                         │                                                    │
                                                                         ◀──────────── /vlm_live/result, situation, object_hints ┘
                                                                         ▼
                                               event_translator → event_forwarder ─ HTTP POST JSON ─▶ Local ACS
```

- ACS로 나가는 길은 IPC의 VLM `event_forwarder.py` 하나다. amr_vision은 ACS로 직접 보내지 않는다.
- 실시간 인식 결과(박스·거리·막힘)는 ROS 토픽으로 기체 안(IPC·Jetson·주행)에서만 쓴다. ACS는 이벤트만 받는다.

## 2. ACS 회신으로 정해진 것 (11/20)

| 항목 | 값 |
|---|---|
| 받는 곳 | 개발 서버 `POST http://192.168.0.177/api/acs/v1/vlm/events` (수신 API 배포 전). 현장 주소는 VLM `acs_url` 실행 설정 |
| 기체 구분 | `manufacturer` + `serial_number` — 리프트형 `HANA_AI` / `HA-AMR-001`, 컨베이어형 `HANA_AI` / `HA-AMR-002` |
| 시각 | `time`은 시간대 포함(`+09:00`), `stamp_ns`는 촬영 시각(amr `header.stamp`와 같은 값) |
| 중복 | `delivery_id`는 결과마다 고유, 재전송 시 같은 값. ACS는 `serial_number` + `delivery_id`로 거름 |

VLM 반영: 커밋 2bf8b54(11/20). 미회신(요청 크기 400 KB, 인증, 4xx 처리)은 VLM 문서 "ACS 쪽과 정할 것"에 있다.

## 3. 기체별 ROS 분리 (제안, 미결정)

amr_vision 토픽에는 기체 구분이 없다. 리프트형·컨베이어형이 같은 네트워크·같은 domain 61에 있으면 두 기체 토픽이 섞인다.
기체마다 ROS domain을 다르게(예: 61 / 63) 두는 것을 제안한다. 네임스페이스 방식은 amr·VLM 토픽 이름을 모두 바꿔야 해서 일이 크다.

## 4. 막힘 이벤트 필드의 amr 출처

막힘 여부는 amr `/amr/vision/path_block`(`amr_vision_msgs/PathBlock`)이 정하고, VLM은 이벤트로 바꾸고 설명을 붙인다.

| 이벤트 필드 | amr 원본 | 내용 |
|---|---|---|
| `block_id` | `block_id` | 막힘 구간 번호. amr을 다시 켜면 1부터 |
| `blocked_s` | `held_s` | 막힌 시간(초) |
| `nearest_m` | `nearest_m` | 통로 안 가장 가까운 장애물 앞 거리(m, 바닥 기준). 없으면 null |
| `widest_gap_m` | `widest_gap_m` | 앞 0.8 m 띠에서 가장 넓은 빈 틈. 0.9 m 미만이 1초 이어지면 BLOCKED |
| `visible_half_m` | `visible_half_m` | 카메라가 보는 좌우 반폭(m) |
| `blind_m` | `blind_m` | 카메라 사각 거리(m) |
| `blind_hold` | `blind_hold` | 장애물이 사각으로 들어가 막힘 유지 중 |
| `wall` | `wall` | 막은 것이 벽 |
| `points` | `points` | 통로 안 장애물 점 수 |
| `object_ids` | `object_ids` | 막은 물체 id (`/amr/vision/detections` id) |
| `objects[].class_id` | `/amr/vision/detections` `results[0].class_id` | 아래 물체 값 규칙 |

### 물체 값 규칙 (amr 정의)

| 항목 | 값 |
|---|---|
| `id` | `t<n>` YOLO 추적 / `o<n>` 깊이 장애물·등록 물체 추적 / `o<n>-<k>` 나눈 조각 / `f<n>` 그 밖. 영구 번호 아님(재시작·놓침 시 바뀜) |
| `class_id` | `person`, `AMR`, `cart`, `forklift`, `palletjack`(YOLO 5종), `obstacle`(깊이 장애물), `registered:<이름>`(등록 물체, 예 `registered:our_amr`) |

## 5. amr_vision ROS 출력 (IPC 안)

ACS가 직접 받지는 않는다. domain 61, Fast DDS.

| 토픽 | 타입 | 주기 | QoS | 받는 쪽 |
|---|---|---|---|---|
| `/amr/vision/detections` | vision_msgs/Detection2DArray | ≤10 Hz | RELIABLE depth 5 | ipc_vlm → Jetson |
| `/amr/vision/objects3d` | vision_msgs/Detection3DArray | detections와 같음 | RELIABLE | IPC 화면, (제어 쪽 후보) |
| `/amr/vision/path_block` | amr_vision_msgs/PathBlock | 5 Hz, 장애물 없어도 CLEAR로 계속 | RELIABLE depth 10 | ipc_vlm(막힘 이벤트), Jetson, **(주행 2.2.1·2.2.2 후보)** |
| `/amr/vision/obstacle_points` | sensor_msgs/PointCloud2 (x,y,z,height,label) | ≤5 Hz | BEST_EFFORT depth 2 | **(주행 회피 2.2.2 후보)** |
| `/amr/vision/walls` | Detection3DArray | detections와 같음 | RELIABLE | Jetson |
| `/amr/vision/object_labels` | sensor_msgs/Image 16UC1 160×120 | detections와 같음 | RELIABLE | Jetson |
| `/amr/vision/floor_plane` | std_msgs/String JSON | ≤2 Hz | RELIABLE, TRANSIENT_LOCAL | Jetson |
| `/amr/vision/objects` | amr_vision_msgs/TrackedObjectArray | YOLO 주기(~17 Hz) | RELIABLE | (예전 규격, 유지) |
| `/amr/vision/ground_range` | std_msgs/String JSON (사람 접지 거리) | detections와 같음 | RELIABLE | 아직 없음 |
| `/amr/vision/status` | diagnostic_msgs/DiagnosticArray | 1 Hz | RELIABLE | 상태 확인(정상 `processing`, 이상 시 WARN) |

- 모든 결과의 `header.stamp`는 원본 컬러 영상 촬영 시각, `frame_id`는 카메라 광학 좌표다(카메라 기준, 지도 좌표 아님).
- 촬영 후 500 ms가 지난 프레임은 내지 않는다. 결과가 없어도 빈 배열로 낸다.
- 주행 쪽(2.2.1 감속·정지, 2.2.2 우회)이 `path_block`·`obstacle_points`를 입력으로 쓸지는 아직 협의 전이다.

## 6. 실영상 입력 준비

| 용도 | 자료 |
|---|---|
| 기록 재생 | 개발 PC WSL `~/laptop_records` (10-28 ~ 11-17 노트북 실시간 기록, 원본 RGB·깊이·결과) |
| 실시간 | 테스트 PC 0.14 / 노트북: `ros2 launch amr_vision camera.launch.py` → `vision.launch.py detections_enable:=true` → VLM `ipc.launch.py` |
| ACS 대역 | VLM `tools/acs_mock/server.py` (`/api/acs/v1/vlm/events`도 받음). ACS 배포 후 `acs_url`만 바꿈 |
