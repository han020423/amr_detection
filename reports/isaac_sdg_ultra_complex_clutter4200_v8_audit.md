# Isaac Sim 합성 데이터셋 감사

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\isaac_sdg_ultra_complex_clutter4200_v8`
- train/audit 이미지: 1,470/416
- train/audit bbox: 12,780/3,592
- 빈 이미지: train 0, audit 0
- train/audit 정확 중복: 0건

## 클래스 분포

| 클래스 | bbox | 포함 이미지 | 16px 미만 bbox |
| --- | ---: | ---: | ---: |
| AMR | 1,494 | 1,217 | 107 |
| cart | 4,124 | 1,857 | 5 |
| forklift | 2,606 | 1,737 | 0 |
| palletjack | 3,206 | 1,769 | 0 |
| person | 4,942 | 1,870 | 12 |

## 판정

- 이미지·라벨 연결과 YOLO 좌표 범위 검사를 통과함
- contact sheet에서 클래스 의미, 부품 단위 bbox, 바닥 침투를 사람이 확인해야 함
- 합성 audit은 생성 품질 확인용이며 모델 성능 평가에는 사용하지 않음
