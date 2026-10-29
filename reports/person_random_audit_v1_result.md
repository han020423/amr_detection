# Person 라벨 무작위 파일럿 검수 결과

- CVAT Task 15의 저장된 스냅샷. Job 상태: 56=in progress, 57=in progress. 사용자가 person 위주로 확인 완료했다고 알림.
- 이미지 150장, 초안 박스 290개 → 현재 저장본 286개.
- person 박스 97개 → 93개: 삭제 4개, 추가 0개.
- person 외 클래스의 추가/삭제/이동 후보: 0개. 이번에는 다른 클래스를 완료 검수한 것으로 해석하지 않음.
- 층별 20장·촬영 묶음별 한 장의 파일럿 표본이므로 전체 데이터의 person 오라벨률로 일반화하지 않음.
- 원본 라벨·현재 학습셋·Validation/Test·모델은 수정하지 않음.

## Person 검수층별

| 검수층 | 이미지 | person 변경 이미지 | person 삭제 | person 추가 |
| --- | ---: | ---: | ---: | ---: |
| person_present_addverb | 20 | 0 | 0 | 0 |
| person_present_loco | 20 | 3 | 3 | 0 |
| person_present_aihub | 20 | 1 | 1 | 0 |
| person_absent_addverb | 20 | 0 | 0 | 0 |
| person_absent_loco | 20 | 0 | 0 | 0 |
| person_absent_aihub | 20 | 0 | 0 | 0 |
| addverb_AMR | 15 | 0 | 0 | 0 |
| addverb_cart | 15 | 0 | 0 | 0 |

## 변경 프레임

| CVAT frame (1부터) | 출처 | 층 | 변경 | 클래스 | 기존/신규 박스 xyxy |
| ---: | --- | --- | --- | --- | --- |
| 28 | loco | person_present_loco | removed | person | (1262.1, 251.3, 1279.6, 329.9) |
| 30 | loco | person_present_loco | removed | person | (245.0, 424.1, 289.5, 559.6) |
| 36 | loco | person_present_loco | removed | person | (791.9, 239.7, 831.9, 384.4) |
| 51 | aihub | person_present_aihub | removed | person | (265.7, 978.7, 391.5, 1260.0) |

## 해석

- 삭제된 person 박스는 LOCO 3개, AI-Hub 1개. Addverb 표본의 person 박스는 변경 없음.
- LOCO 삭제 박스의 이전 라벨 출처: human_review_v1 3개. 과거 Job 완료 이력만으로 현재 person 기준의 일관성을 보증할 수 없음.
- 세 데이터셋의 person 미표기 표본 각 20장에서는 새 person 박스가 추가되지 않음.
- frame 28의 삭제 박스는 화면 오른쪽 끝의 아주 작은/부분 가림 대상, frame 36은 운반함 사이의 먼 대상에 해당하므로 '오라벨'인지 '작거나 가린 사람은 제외' 기준인지 확인 필요.
- 삭제 4개만으로 현재 모델의 성능 하락 원인을 설명할 수 없으며, 추가 학습 전에 person의 작은·부분 가림 객체 기준을 먼저 고정해야 함.
