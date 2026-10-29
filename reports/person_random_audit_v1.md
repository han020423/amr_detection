# Person 라벨 품질 파일럿 및 Addverb AMR/cart 검수

- 기존 혼합 실사 Train 고유 21,251장에서만 추출. 합성·Validation·Test·이전 Task 14의 300장은 제외.
- 데이터셋별 person 있음/없음 각 20장씩 120장, Addverb AMR/cart 각 15장씩 30장; 총 150장.
- 난수 seed 20260929; 출처·라벨 유무 층 내 무작위 표본. 촬영 묶음별 최대 1장.
- 기존 Train 라벨을 수정 가능한 CVAT 초안으로 등록. 새 모델 예측이나 확정 정답이 아님.
- person 없음은 다른 클래스 박스도 없다는 뜻이 아님. 사진 전체에서 누락된 사람을 확인해야 함.
- 층별 20장과 묶음 중복 제한은 심각한 문제를 찾는 파일럿용이며 전체 이미지의 오류율 추정으로 일반화하지 않음.
- 원본·기존 학습셋·고정 평가셋·모델은 변경하지 않음.

| 검수층 | 장수 | 후보 모집단 이미지 |
| --- | ---: | ---: |
| person_present_addverb | 20 | 5665 |
| person_present_loco | 20 | 861 |
| person_present_aihub | 20 | 267 |
| person_absent_addverb | 20 | 9983 |
| person_absent_loco | 20 | 3437 |
| person_absent_aihub | 20 | 738 |
| addverb_AMR | 15 | 1449 |
| addverb_cart | 15 | 303 |

- 기존 박스 초안: 290개
- 이미지/annotation 패키지: `C:\Users\RND-001\prj\amr_detection\data\processed\cvat_person_random_audit_v1`
- 원본 대응표: `C:\Users\RND-001\prj\amr_detection\data\processed\cvat_person_random_audit_v1\mapping.csv`

## 로컬 CVAT 등록

- Task 15 `Person Label Random Audit V1 (150)` 등록 완료
- 이미지 150장, 기존 5클래스 박스 초안 290개
- Job 56: frame 0–99 (100장)
- Job 57: frame 100–149 (50장)
- 검수 후 export하기 전까지 이 표본을 학습에 반영하지 않음
