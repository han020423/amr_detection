# Isaac Sim 합성 데이터셋 감사

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\isaac_sdg_v1_5000`
- train/audit 이미지: 4,215/645
- train/audit bbox: 7,656/1,226
- 빈 이미지: train 298, audit 41
- train/audit 정확 중복: 0건

## 클래스 분포

| 클래스 | bbox | 포함 이미지 | 16px 미만 bbox |
| --- | ---: | ---: | ---: |
| AMR | 1,989 | 1,989 | 266 |
| cart | 3,059 | 2,392 | 10 |
| forklift | 1,064 | 1,064 | 0 |
| palletjack | 1,116 | 1,091 | 20 |
| person | 1,654 | 1,654 | 15 |

## 판정

- 이미지·라벨 연결과 YOLO 좌표 범위 검사를 통과함
- contact sheet에서 클래스 의미, 부품 단위 bbox, 바닥 침투를 사람이 확인해야 함
- 합성 audit은 생성 품질 확인용이며 모델 성능 평가에는 사용하지 않음
