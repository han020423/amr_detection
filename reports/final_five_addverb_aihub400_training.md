# Addverb 전체 + AI-Hub 검수 400장 추가 학습 결과

> 완료: 2026-09-16 15:39 KST  
> 사람 검수를 마친 Job 9~12만 사용하고 미검수 Job 13~14는 제외

## 학습 조건

- 클래스: `AMR`, `cart`, `forklift`, `palletjack`, `person`
- 제외 클래스: `pallet`, `ladder`
- 기존 Addverb 전체 기반 학습 manifest 17,870개에 신규 AI-Hub Train 264장을 2회 노출
- 최종 학습 manifest 18,398개, 고유 이미지 17,344장
- 신규 400장은 촬영 시퀀스 기준 Train 264 / Validation 71 / Test 65로 분리
- YOLO11s, 640 px, batch 32, AdamW, lr0 0.0001
- 14 epoch에서 조기 종료, best epoch 9
- 초기 가중치: 이전 Addverb 전체 5-class 모델

## 최종 평가

| 평가셋 | 이미지 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 기존 AI-Hub 고정 Test | 130 | 0.7728 | 0.4848 | 0.5686 | 0.3722 |
| 확장 AI-Hub Validation | 201 | 0.7865 | 0.5869 | 0.6727 | 0.4532 |
| 확장 AI-Hub Test | 195 | 0.8314 | 0.4648 | 0.5565 | 0.3674 |
| Addverb Test | 1,992 | 0.6636 | 0.5904 | 0.5788 | 0.2978 |
| LOCO Test | 423 | 0.6183 | 0.3487 | 0.3535 | 0.1678 |

AI-Hub 확장 Test는 자동 후보의 오탐·미탐이 많아 별도 검수한 어려운 표본이
추가되어 있으므로, 이전 모델과의 공정한 비교에는 기존 고정 Test 130장을 사용한다.

## 이전 Addverb 전체 모델과 동일 테스트 비교

| 평가셋 | 이전 mAP@50 | 신규 mAP@50 | 변화 | 이전 mAP@50-95 | 신규 mAP@50-95 | 변화 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AI-Hub 고정 Test 130 | 0.5629 | 0.5686 | +0.0057 | 0.3879 | 0.3722 | -0.0157 |
| Addverb Test | 0.5646 | 0.5788 | +0.0142 | 0.2904 | 0.2978 | +0.0074 |
| LOCO Test | 0.3433 | 0.3535 | +0.0102 | 0.1509 | 0.1678 | +0.0170 |

추가 400장으로 세 도메인의 mAP@50은 모두 소폭 상승했다. 그러나 AI-Hub의
mAP@50-95 하락은 박스 위치 정밀도까지 포함한 성능이 개선되지 않았다는 뜻이다.
따라서 신규 모델은 다음 자동 라벨링용 Seed 후보로는 유효하지만 최종 모델로
확정할 정도의 개선은 아니다.

## 클래스별 변화

### AI-Hub 고정 Test 130장

| 클래스 | 이전 mAP@50 | 신규 mAP@50 | 변화 |
| --- | ---: | ---: | ---: |
| cart | 0.3158 | 0.3138 | -0.0020 |
| forklift | 0.9008 | 0.8220 | -0.0788 |
| palletjack | 0.4736 | 0.4748 | +0.0012 |
| person | 0.5615 | 0.6640 | +0.1025 |

사람은 뚜렷하게 개선됐지만 forklift가 하락해 전체 상승 폭을 상쇄했다. cart와
palletjack은 사실상 정체 상태다.

### Addverb Test 1,992장

| 클래스 | 이전 mAP@50 | 신규 mAP@50 | 변화 |
| --- | ---: | ---: | ---: |
| AMR | 0.5262 | 0.4786 | -0.0476 |
| cart | 0.1026 | 0.2084 | +0.1058 |
| forklift | 0.8658 | 0.8555 | -0.0102 |
| palletjack | 0.7674 | 0.7686 | +0.0012 |
| person | 0.5611 | 0.5830 | +0.0219 |

AI-Hub에 AMR 정답이 없어 AMR 성능은 하락했고, 새 검수 데이터에서 보강된 cart와
person은 개선됐다. cart는 두 배가량 상승했지만 절대 mAP@50 0.2084로 여전히 부족하다.

## 결론

- 검수 400장 추가 효과는 존재하지만 전체적으로 0.6~1.4%p 수준의 소폭 개선
- person과 Addverb cart 개선 확인
- AI-Hub forklift 및 Addverb AMR 하락 확인
- 확장 AI-Hub Validation–Test mAP@50 차이 11.6%p로 일반화 문제 잔존
- 다음 단계는 같은 장면을 더 추가하기보다 cart·palletjack·AMR 희소 사례를 우선 검수하고, 시퀀스 다양성을 높이는 방향이 적절함

## 산출물

- best weight: `runs/final_five_no_pallet/yolo11s_final_five_addverb_aihub400_v1/weights/best.pt`
- metrics JSON: `runs/final_five_no_pallet/yolo11s_final_five_addverb_aihub400_v1/summary.json`
- 데이터 준비 보고서: `reports/final_five_addverb_aihub400_preparation.md`
