# VLM 프로젝트 요청: 카메라 드라이버 180° 회전 적용 (2026-10-23)

> **반영 완료(2026-10-23, 사용자 지시로 amr 세션이 수행)**: Windows `prj/vlm/launch/vlm.launch.py` CAMERA_ARGS 수정,
> WSL `~/vlm/launch/vlm.launch.py`와 `~/vlm/ros2_install/vlm_bridge/share/vlm_bridge/launch/vlm.launch.py`에 같은 파일 복사.
> `amr_handoff_2026-10-22.md` 3장도 수정함. VLM 세션은 아래 5장 확인만 하면 된다.

결정: AMR에 뒤집어 단 Gemini 335L 영상은 **카메라 노드(드라이버)에서 한 번 돌려** 모든 프로그램이 정방향을 받는다.
amr_detection 쪽은 반영·시험 완료. VLM 쪽은 아래 CAMERA_ARGS만 바꾸면 된다.

## 1. 바꿀 것: `launch/vlm.launch.py` CAMERA_ARGS

기존 항목은 그대로 두고 세 항목 추가:

```python
CAMERA_ARGS = {'depth_registration': 'true', 'align_mode': 'SW', 'align_target_stream': 'COLOR',
               'enable_color': 'true', 'enable_depth': 'true', 'enable_frame_sync': 'true',
               'depth_colorizer_mode': 'none', 'enable_point_cloud': 'false',
               'enable_color_undistortion': 'true',
               'color_width': '640', 'color_height': '480', 'color_fps': '30',
               'depth_width': '640', 'depth_height': '480', 'depth_fps': '30',
               # 뒤집어 단 카메라를 드라이버에서 정방향으로 돌린다(K도 함께 바뀜).
               # MJPG면 드라이버가 회전을 조용히 무시하므로 컬러는 RGB(USB 3 직결 필요, 약 46MB/s).
               'color_format': 'RGB', 'color_rotation': '180', 'depth_rotation': '180'}
```

## 2. 왜 RGB인가 (VLM 쪽 10:44 시험 결과와 이어짐)

- 기존 설정(컬러 MJPG)에 `color_rotation`/`depth_rotation: 180`만 넣으면 드라이버 로그에는 "rotation: 180"이 나오지만
  발행 영상과 camera_info K는 바뀌지 않는다(VLM `results/camera_rotation_20261023/comparison.json`과 같은 결과).
- `color_format: RGB`를 같이 주면 회전이 실제로 적용된다(amr 쪽 시험, domain 62, 같은 CAMERA_ARGS):

| 확인 | 결과 |
|---|---|
| 컬러·깊이 영상 | 회전 없는 원본을 180° 돌린 것과 일치(컬러 평균차 5.6), 깊이 경계가 컬러 물체와 맞음 |
| camera_info K (컬러=깊이) | cx 321.42→317.58, cy 239.09→239.91 (= 639−cx, 479−cy, 정확) |
| 주기 | 컬러 30.1Hz, 깊이 30.1Hz |
| 카메라 드라이버 CPU | 20% (기존 MJPG 21%) |
| amr (image_rotation_deg 0) | 정렬 검사 오류 0, YOLO 17.8Hz, detections 9.9Hz, 기존 방식과 장애물 결과 같음 |
| 영상 인코딩 | `rgb8` (ipc_vlm이 이미 rgb8/bgr8 처리) |

## 3. VLM 쪽 영향

- `/camera/color/image_raw`가 **정방향**으로 나온다. VLM이 따로 돌릴 필요 없음.
- `/amr/vision/detections` 박스·위치도 정방향 영상 기준 → **VLM에서 박스를 돌리는 코드 불필요**
  (전달 문서 `amr_handoff_2026-10-22.md` 3장의 "VLM이 영상을 돌리면 박스도 돌려야 한다"는 더 이상 해당 없음).
- camera_info K가 회전값으로 바뀐다(cx≈317.6, cy≈239.9). K를 쓰는 코드는 토픽 값을 그대로 쓰면 된다.
- **카메라는 USB 3 직결.** RGB는 USB 전송량이 MJPG(약 20MB/s)보다 많아(약 46MB/s) USB 2·연장선에서는 안 될 수 있다.
- `ipc_vlm.json`의 `camera.source: v4l2`(직접 장치 열기) 경로를 쓰면 이 회전이 적용되지 않는다. ROS 경로(`camera_source:=ros`)만 해당.

## 4. 순서 주의 (중요)

- amr 전달본(`AMR_IPC_INT8_WBF_RAG`)은 **이미 `image_rotation_deg: 0`**(드라이버 회전 전제)으로 바뀌었다.
- CAMERA_ARGS를 바꾸기 전에 VLM 카메라 launch + amr을 같이 띄우면 amr이 뒤집힌 영상을 그대로 처리한다
  (바닥 추정 실패·장애물 틀어짐). **다음 공동 시험 전에 CAMERA_ARGS를 먼저 바꿀 것.**
- 되돌릴 때는 두 곳을 같이: CAMERA_ARGS 세 항목 삭제 + amr `vision.yaml` `image_rotation_deg: 180`.

## 5. 바꾼 뒤 확인 (같은 domain 61 환경)

```bash
ros2 launch vlm_bridge camera.launch.py
```
```bash
ros2 topic echo --once /camera/color/camera_info --field k
```
- k의 cx≈317.58, cy≈239.91이면 회전 적용. 321.42, 239.09면 미적용(형식이 RGB인지 확인).
- 화면(예: amr `show_window:=true`)에서 영상이 정방향인지 확인.

## 6. 같이 고칠 문서 (VLM 쪽)

- `reports/amr_handoff_2026-10-22.md` 3장(카메라 180°): "드라이버에서 회전, VLM은 정방향 영상·박스를 그대로 사용"으로 수정.
- `reports/registered_object_plan_2026-10-22.md`: 필요하면 카메라 설정 메모 추가.
