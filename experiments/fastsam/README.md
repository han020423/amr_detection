# FastSAM 시험 (2026-10-26)

목적: 깊이 덩어리에서 맞닿은 물체(책상·의자·AMR)가 한 박스로 묶이는 문제를 RGB 분할 모델로 나눌 수 있는지,
CPU에서 얼마나 걸리는지 확인한다. **노드·설정·워크스페이스(AMR_IPC_INT8_WBF_RAG)와 무관한 시험**이다.

- 기록(`~/amr_vision_records`)만 읽는다. 카메라·ROS·노드에 접근하지 않는다.
- 패키지는 WSL에 이미 있는 ultralytics 8.4.146 / torch 2.9.1을 읽기만 한다(새 설치 없음).
- 가중치: `models/FastSAM-s.pt` (23,851,578 B, sha256 c9f78716…6d0844, Ultralytics assets v8.3.0에서 받음).

## 1차 결과 (FastSAM-s, CPU 4스레드, 640, 그림 `out/`)

- 09:40 기록(최소 높이 5cm로 책상+AMR이 붙던 #1785·#1186·#738·#1081)과 10:01 기록(10cm에서도 의자+AMR이 붙은 #374·#669).
- 좋은 점: AMR이 자기 마스크를 받아 따로 박스가 됨(#1785·#669, 깊이만으로는 못 가르던 경우). 칸막이 뒤 반쯤 가린 사람도 분리(#1186).
- 문제: ① 마스크가 안 덮인 나머지 점(책상·의자 다리 등)이 한 무리로 남아 책상 박스가 여전히 AMR 쪽까지 넓음
  → 나머지를 깊이로 다시 나누는 단계가 필요. ② 가까운 칸막이가 판·틀 마스크로 쪼개져 박스 증가(프레임당 9.0→12.2).
- 시간: 중앙 86ms, 90% 101ms (첫 장은 준비 1초). YOLO 추론(+추적)과 비슷한 무게라 CPU에서 10Hz로 같이 돌리기는 어려움.
  등록 비교 worker(2Hz)에서만 쓰거나, OpenVINO로 바꿔 IPC Intel GPU에서 재는 것이 다음 확인 거리.

## 속도 (WSL 10코어, `bench_speed.py` 단독 / `load_loop.py` + amr 노드 동시)

- 단독(기록 20장): 640 75ms(13 FPS), 480 50ms(20 FPS), 320 31ms(32 FPS). 스레드 2·4·8 차이 거의 없음.
- 같은 PC YOLO(INT8+사람 WBF+추적, 실시간 기록 timing): 57~60ms(약 17 FPS).
- 동시 실행(domain 62, 기록 영상 30Hz 재발행, FastSAM 640·2스레드 별도 프로세스):

| FastSAM | YOLO(objects) | detections | FastSAM 실제 |
|---|---|---|---|
| 없음 | 16.9Hz | 9.9Hz | – |
| 2Hz | 16.9Hz | 9.8Hz | 2.0 FPS (107ms) |
| 10Hz 목표 | 7.1Hz | 7.2Hz | 8.9 FPS |
| 최대 | 6.9Hz | 7.0Hz | 9.6 FPS |

  → 2Hz(등록 비교 주기)는 영향 없음, 매 프레임은 YOLO가 절반 아래로 떨어져 CPU로는 불가.

## 참고 사례 (2026-10-26, 원문 읽음: 사용자가 받은 `Downloads/hozic(samodejno_zaznavanje).pdf`)

- Hožič, Primšar, Špiclin, Bizjak, "Samodejno zaznavanje ovir z RGB+D kamero za vodenje avtonomnega mobilnega robota",
  ERK 2024, 567~572쪽 (류블랴나 대학 전기공학부). COBISS-ID 209328899.
- 환경: IHS 화물 AMR(LiDAR 2개 15cm 높이, 최고 2m/s), RealSense D435를 높이 36cm·정면 수평 고정. 요구 20Hz 이상(2m/s에서 10cm).
- 방법: 깊이 0 픽셀을 최근 n프레임 최댓값으로 채움 → 손 대응점+RANSAC 아핀으로 깊이-컬러 정렬 → FastSAM(SAM은 6.3초/장이라 제외)
  → 마스크 깊이 점에서 급변 지점으로 끊어 가장 큰 무리 → 가까운 쪽 중앙값을 거리로.
  바닥은 고정 캘리브레이션([R|t], 높이 360mm) 기준 높이로 제거(매 프레임 바닥 추정 없음). ByteTrack으로 m프레임 연속 검출만 인정.
- 속도(전체 처리, Ryzen 5 5600X + RTX 3060 GPU): YOLOv8 11ms(90.9fps), FastSAM 35ms(28.6fps), SAM 6300ms.
- 평가: 현장 영상 5개 눈 확인. 오검출 0, 놓침 1(공중 금속 막대). 카메라 회전 시 외부 파라미터 수동 보정 필요. 벽은 약함(평가 제외).
- 시사점: FastSAM 매 프레임은 GPU 전제(우리 CPU 단독 13fps와 일관). 바닥은 고정 캘리브레이션 = 현장 표준과 같음.
  연속 프레임 확정은 우리 obstacle_track_confirm_frames와 같은 방식. 근거 수준은 낮음(정량 평가 없음).
- 같은 연구실 Hauptman 외, ERK 2024 "Določanje ravnine ..." — RealSense 깊이로 바닥 평면 → 빈 길/장애물, 딥러닝 없음(원문 미확인).
- erk.fe.uni-lj.si는 이 PC에서 접속 안 됨(시간 초과·거부).
- 비슷한 공개 사례: FusionVision(arXiv 2403.00175, YOLO→FastSAM→3D), APREBot(arXiv 2509.24733, YOLO→ByteTrack→깊이 영역 확장).

실행(WSL):

```
cd /mnt/c/Users/RND-001/prj/amr_detection/experiments/fastsam
python3 split_clusters.py ~/amr_vision_records/20261026_094004_8fd6cec1 --frames 1785 --min-height 0.05 --out-dir out
```
