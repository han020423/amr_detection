# 무효 결과 — 학습 사용 금지

DigitalTwin 카트의 센티미터 단위가 보정되기 전에 생성된 결과다. 자동 좌표
검사는 통과했지만 시각 감사에서 비현실적인 대형 객체가 확인되어 폐기한다.

# Isaac Sim 합성 데이터셋 감사

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\isaac_sdg_v1_preview_20_final`
- train/audit 이미지: 0/20
- train/audit bbox: 0/52
- 빈 이미지: train 0, audit 1
- train/audit 정확 중복: 0건

## 클래스 분포

| 클래스 | bbox | 포함 이미지 | 16px 미만 bbox |
| --- | ---: | ---: | ---: |
| AMR | 9 | 9 | 3 |
| cart | 15 | 14 | 0 |
| forklift | 8 | 8 | 0 |
| palletjack | 9 | 9 | 0 |
| person | 11 | 11 | 0 |

## 판정

- 이미지·라벨 연결과 YOLO 좌표 범위 검사를 통과함
- contact sheet에서 클래스 의미, 부품 단위 bbox, 바닥 침투를 사람이 확인해야 함
- 합성 audit은 생성 품질 확인용이며 모델 성능 평가에는 사용하지 않음
