# Isaac Sim 합성 데이터셋 감사

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\isaac_sdg_v1_pilot_500_v1`
- train/audit 이미지: 394/77
- train/audit bbox: 915/177
- 빈 이미지: train 15, audit 4
- train/audit 정확 중복: 0건

## 클래스 분포

| 클래스 | bbox | 포함 이미지 | 16px 미만 bbox |
| --- | ---: | ---: | ---: |
| AMR | 177 | 177 | 24 |
| cart | 369 | 282 | 0 |
| forklift | 118 | 114 | 0 |
| palletjack | 232 | 202 | 1 |
| person | 196 | 196 | 3 |

## 판정

- 이미지·라벨 연결과 YOLO 좌표 범위 검사를 통과함
- contact sheet에서 클래스 의미, 부품 단위 bbox, 바닥 침투를 사람이 확인해야 함
- 합성 audit은 생성 품질 확인용이며 모델 성능 평가에는 사용하지 않음
