# LOCO 5,593장 통합 라벨 풀 v1

## 범위

- 기존 정제본 4,399장 + 최근 CVAT 검수본 1,194장 = 5,593장
- LOCO 원본 5,593장과 경로 집합 일치, 중복 원본 경로 0장
- 수동 검수 3,732장 / 자동 채택 1,861장
- annotation 8,998개, 빈 라벨 이미지 2,910장
- 원본 이미지·기존 라벨·CVAT 내보내기 수정 없음
- 이미지 저장: hardlink 5,593장, copy 0장

## 라벨 출처

- `audited_auto_accept`: 60장
- `audited_candidate_empty`: 1,801장
- `cvat_remaining_1194`: 1,194장
- `human_review_v1`: 1,295장
- `human_review_v2`: 1,243장

## 클래스별 annotation

- `AMR`: 0개
- `cart`: 3,930개
- `forklift`: 576개
- `palletjack`: 2,756개
- `person`: 1,736개

## 사용 제한 및 다음 단계

- 기존 split은 출처 기록(`previous_split`)일 뿐, 새 학습 split이 아니다.
- 자동 채택 1,861장은 사람 전수 검수본과 구별해야 한다.
- 학습용 data.yaml은 생성하지 않았다. 촬영 그룹 재분할·누수 검사가 다음 단계다.
- 출력 이미지는 원본의 하드링크일 수 있으므로 직접 편집하지 않는다.

manifest: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_all_5593_pool_v1\manifest.csv`  
통계: `C:\Users\RND-001\prj\amr_detection\reports\loco_all_5593_pool_v1_class_statistics.csv`
