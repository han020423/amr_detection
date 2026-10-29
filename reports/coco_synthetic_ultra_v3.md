# 초고난도 Isaac Sim v8 추가 학습 비교

- 기존 Train 30,303회 + 초고난도 합성 2,004장 = 32,307회 노출
- YOLO11s COCO 초기 가중치, 640px, 30 epoch, batch 32, seed 42
- 초고난도 합성은 Train에만 추가하고 모델 선택과 최종 평가는 고정 실사 분할만 사용
- 선택 epoch: 장면 균형 기준 29, 초고난도 추가 21
- 선택 가중치: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_ultra_v3\yolo11s_coco_scene_balanced_hard_ultra_30\weights\epoch20.pt`

| 도메인 | 기준 Val mAP@50 | 초고난도 Val mAP@50 | 기준 Test mAP@50 | 초고난도 Test mAP@50 | Test 차이 |
| --- | ---: | ---: | ---: | ---: | ---: |
| aihub | 0.7155 | 0.6726 | 0.6637 | 0.6579 | -0.0059 |
| addverb | 0.6499 | 0.6732 | 0.6297 | 0.6621 | +0.0324 |
| loco | 0.6794 | 0.6463 | 0.7157 | 0.6763 | -0.0394 |
| **세 도메인 평균** | 0.6816 | 0.6640 | 0.6697 | 0.6654 | -0.0043 |

## 판단

- Addverb Test mAP@50은 +0.0324 개선됐지만 AI-Hub -0.0059, LOCO -0.0394로 감소했다.
- 세 도메인 Test 평균은 0.6697→0.6654 (-0.0043)로, 전체 범용 모델을 교체할 근거는 부족하다.
- 초고난도 추가 모델은 복잡 물류 장면 후보로 보관하고, 실제 목표 카메라와 가까운 별도 평가셋에서 최종 채택 여부를 정한다.


## 해석 제한

- 기준 모델보다 총 5,142장의 고난도 합성을 더 보므로 데이터 효과와 추가 step 효과가 함께 포함된다.
- 한 seed 비교이며 실제 AMR 전면 카메라 현장 데이터가 없어 현장 일반화를 확정할 수 없다.
- 합성 audit은 생성 품질검사용이었고 독립 성능평가에는 사용하지 않았다.

- 학습 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_coco_synthetic_ultra_v3\data.yaml`
- 평가 결과: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_ultra_v3\yolo11s_coco_scene_balanced_hard_ultra_30\fair_summary.json`
