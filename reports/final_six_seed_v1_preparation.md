# 최종 6-class Seed v1 데이터 준비

> 목적: AI-Hub 미검수 이미지 자동 라벨 후보 생성용, 최종 배포 모델 아님

## 학습 구성

- 전체 학습 항목: 1,808개, 실제 고유 이미지: 1,028장
- AI-Hub 검수 Train: 390장 × 3회 = 1,170개 항목
- Addverb replay: 138장
- LOCO 안전 Train: 500장
- 고정 AI-Hub validation/test: 30/30장
- split 사이 동일 이미지 경로 중복: 0건

## 학습 노출 기준 클래스 분포

| ID | 클래스 | bbox | 비율 |
| ---: | --- | ---: | ---: |
| 0 | AMR | 108 | 1.10% |
| 1 | cart | 442 | 4.52% |
| 2 | forklift | 299 | 3.06% |
| 3 | pallet | 7,764 | 79.41% |
| 4 | palletjack | 737 | 7.54% |
| 5 | person | 427 | 4.37% |

## 해석 주의

- AI-Hub 반복은 원본 증강이 아니라 학습 sampler에서의 의도적 반복 노출임
- LOCO에는 person·AMR·cart annotation이 없으므로 해당 클래스 평가에는 사용하지 않음
- 이 Seed의 채택 기준은 최종 mAP보다 다음 AI-Hub 후보의 검수 precision/recall 개선임
