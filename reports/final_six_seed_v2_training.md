# 최종 6-class Seed v2 학습 결과

> 완료: 2026-09-16T11:43:18+09:00  
> Seed v1 checkpoint에서 검수 확정 AI-Hub 1,050장으로 미세조정

## 학습 조건

- 학습 항목: 2,218개
- YOLO11s, 640 px, batch 16, AdamW, lr0 0.0001
- 완료/best epoch: 30/27
- Validation 130장으로 best 선택, Test 130장은 최종 평가에만 사용

## 동일 확장 AI-Hub Test 130장 비교

| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Seed v1 | 0.6856 | 0.4414 | 0.5116 | 0.3677 |
| Seed v2 | 0.7098 | 0.5434 | 0.5828 | 0.4061 |
| 변화 | +0.0242 | +0.1021 | +0.0712 | +0.0384 |

## Seed v2 독립 평가

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_expanded_val | 0.8479 | 0.6027 | 0.7109 | 0.4733 |
| aihub_expanded_test | 0.7098 | 0.5434 | 0.5828 | 0.4061 |
| aihub_legacy_test30 | 0.6118 | 0.2130 | 0.2217 | 0.1043 |
| addverb_test | 0.5587 | 0.4652 | 0.4460 | 0.1932 |
| loco_test | 0.4820 | 0.3237 | 0.3038 | 0.1257 |

## 기존 Seed v1 대비 데이터셋별 변화

| 평가 | Seed v1 mAP@50 | Seed v2 mAP@50 | 변화 |
| --- | ---: | ---: | ---: |
| AI-Hub 확장 Test 130장 | 0.5116 | 0.5828 | +0.0712 |
| Addverb Test 1,992장 | 0.5184 | 0.4460 | -0.0724 |
| LOCO Test 423장 | 0.2838 | 0.3038 | +0.0200 |

- AI-Hub 미검수 이미지의 다음 후보를 만드는 목적에는 Seed v2를 채택한다.
- Addverb 성능 하락이 있으므로 Seed v2를 현장 배포용 최종 모델로 확정하지 않는다.
- 확장 AI-Hub Test에서 forklift·pallet·palletjack·person은 개선됐지만 cart mAP@50은 0.3282에서 0.3198로 소폭 하락했다.

## 해석 제한

- 신규 600장은 active-learning 선별 표본이므로 무작위 현장 Test가 아님
- AI-Hub 확장 Test에 AMR 양성이 없어 AMR 성능은 Addverb 결과로만 해석
- LOCO는 AMR·cart·person을 라벨링하지 않아 해당 클래스 통합 평가에 사용하지 않음
