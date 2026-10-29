# Isaac Sim 합성 데이터셋 감사

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\isaac_sdg_hard_v2_pilot200_parts\pilot_hard_v2_hard_small_c00_s00`
- train/audit 이미지: 9/9
- train/audit bbox: 21/21
- 빈 이미지: train 0, audit 1
- train/audit 정확 중복: 0건

## 클래스 분포

| 클래스 | bbox | 포함 이미지 | 16px 미만 bbox |
| --- | ---: | ---: | ---: |
| AMR | 6 | 6 | 4 |
| cart | 17 | 10 | 0 |
| forklift | 5 | 5 | 0 |
| palletjack | 7 | 6 | 0 |
| person | 7 | 7 | 0 |

## 판정

- 이미지·라벨 연결과 YOLO 좌표 범위 검사를 통과함
- contact sheet에서 클래스 의미, 부품 단위 bbox, 바닥 침투를 사람이 확인해야 함
- 합성 audit은 생성 품질 확인용이며 모델 성능 평가에는 사용하지 않음
