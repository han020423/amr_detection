# Isaac Sim 합성 데이터셋 감사

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\isaac_sdg_ultra_complex_clutter2004_v8`
- train/audit 이미지: 1,564/440
- train/audit bbox: 13,592/3,799
- 빈 이미지: train 0, audit 0
- train/audit 정확 중복: 0건

## 클래스 분포

| 클래스 | bbox | 포함 이미지 | 16px 미만 bbox |
| --- | ---: | ---: | ---: |
| AMR | 1,558 | 1,276 | 119 |
| cart | 4,378 | 1,974 | 6 |
| forklift | 2,781 | 1,849 | 0 |
| palletjack | 3,410 | 1,881 | 0 |
| person | 5,264 | 1,988 | 12 |

## 판정

- 이미지·라벨 연결과 YOLO 좌표 범위 검사를 통과함
- contact sheet에서 클래스 의미, 부품 단위 bbox, 바닥 침투를 사람이 확인해야 함
- 합성 audit은 생성 품질 확인용이며 모델 성능 평가에는 사용하지 않음
