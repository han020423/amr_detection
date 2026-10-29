# YOLOE-26S AI-Hub visual prompt 평가

> 완료: 2026-09-15T11:50:51+09:00  
> 학습 없음: 검수한 train bbox에서 클래스별 영상 특징만 추출

## 누수 방지 조건

- train manifest 708개 항목 중 중복 제거한 참조 이미지: 328장
- 고정 validation/test: 30/30장
- 참조와 validation/test 경로 중복: 0/0
- 평가 split 라벨은 visual prompt 생성에 사용하지 않음
- 재사용할 train-only prompt 특징: `C:\Users\RND-001\prj\amr_detection\data\processed\aihub_seed_v3\yoloe26s_visual_prompt_train_unique.npz`

## 전체 결과

| Split | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Validation | 0.3577 | 0.3375 | 0.3543 | 0.2442 |
| Test | 0.4120 | 0.1628 | 0.1993 | 0.1000 |

## Test 클래스별 결과

| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| AMR | - | - | - | - |
| cart | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| forklift | 1.0000 | 0.0000 | 0.0177 | 0.0141 |
| ladder | - | - | - | - |
| pallet | 0.0601 | 0.0204 | 0.0534 | 0.0195 |
| palletjack | 0.0000 | 0.0000 | 0.0195 | 0.0088 |
| person | 1.0000 | 0.7933 | 0.9061 | 0.4577 |

## 해석 기준

- 이 수치는 YOLOE를 재학습한 결과가 아니라 검수 예시를 보고 찾은 결과다.
- 고정 test는 30장뿐이므로 최종 모델 성능이 아니라 다음 라벨 후보 생성 방식 선택에 사용한다.
- 클래스별 결과가 Seed v3보다 나은 경우에만 후보를 합치고, 모든 박스는 계속 사람이 확정한다.
