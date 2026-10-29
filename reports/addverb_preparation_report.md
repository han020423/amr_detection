# Addverb 정제본 준비 보고서

<!-- ADDVERB_PREPARATION_START -->
## Addverb-only 정제본 준비 결과

> 갱신 시각: 2026-09-09T16:08:22+09:00  
> 학습 상태: 시작하지 않음

- 원본: `C:\Users\RND-001\prj\amr_detection\Warehouse_v1i`
- 정제본: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v1`
- 정제본 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v1\data.yaml`
- 중복 판정: 이미지 byte SHA-256 완전 일치
- 보존 정책: 그룹당 한 이미지-label 쌍, 교차 split 중복이면 test > valid > train 우선
- 클래스 처리: 원본 7개 class ID와 이름을 그대로 보존, mapping/변환 없음
- 원본 수정: 없음. 정제본은 독립 파일 복사본이다.

| split | 원본 이미지 | 정제 이미지 | 제외 | 원본 bbox | 정제 bbox |
| --- | --- | --- | --- | --- | --- |
| train | 19795 | 19510 | 285 | 46925 | 46214 |
| valid | 1185 | 1185 | 0 | 2783 | 2783 |
| test | 412 | 412 | 0 | 928 | 928 |
| total | 21392 | 21107 | 285 | 50636 | 49925 |

| 원본 ID | 클래스 | 원본 bbox | 정제 bbox | 제외 bbox |
| --- | --- | --- | --- | --- |
| 0 | AMR | 5194 | 5144 | 50 |
| 1 | cart | 443 | 441 | 2 |
| 2 | forklift | 10555 | 10406 | 149 |
| 3 | ladder | 2217 | 2180 | 37 |
| 4 | pallet | 12722 | 12524 | 198 |
| 5 | palletjack | 9513 | 9387 | 126 |
| 6 | person | 9992 | 9843 | 149 |

제외한 이미지와 대응 label은 285쌍이다. 모든 중복 그룹에서 label 의미가 같음을 확인했다. 제거 상세와 SHA-256은 `reports/addverb_duplicate_report.csv`, 전후 통계는 `reports/addverb_processed_statistics.csv`에 기록했다.
<!-- ADDVERB_PREPARATION_END -->
