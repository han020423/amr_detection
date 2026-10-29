# 모델 가중치 기록

직접 학습·변환한 모델만 Git LFS로 관리한다. 공개 사전학습 모델(`weights/pretrained`,
`weights/huggingface`)은 Ultralytics·HuggingFace에서 다시 받으므로 저장소에 넣지 않는다.
새 모델을 추가하거나 교체하면 이 표에 한 줄을 추가하고 같은 커밋에 넣는다.

| 파일 | SHA256(앞 12자) | 크기 | 출처 | 용도 |
|---|---|---|---|---|
| `models/epoch22.pt` | `096c462d4309` | 72.5MB | `runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt` | 5종(AMR, cart, forklift, palletjack, person) 학습 원본 |
| `ros_ws/src/amr_vision/models/epoch22_int8_openvino_model/` | `030c47a7fac2` (.bin) | 9.2MB | epoch22 OpenVINO INT8 변환 | IPC 배포 후보 |
| `ros_ws/src/amr_vision/models/yolo11s_coco_int8_openvino_model/` | `f533ce5affcf` (.bin) | 9.2MB | COCO YOLO11s INT8 변환 (`scripts/quantize_coco_person_openvino.py`) | 사람 WBF 결합용 |

성능 수치는 `reports/project_report.md`의 "사람 WBF 결합" 절을 기준으로 한다.
