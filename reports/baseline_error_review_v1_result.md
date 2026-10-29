# CVAT Task 14 검수 결과 감사

- 세 Job: 53=completed, 54=completed, 55=completed
- 이미지: 300장, 변경된 이미지: 109장, 최종 빈 라벨: 60장
- 박스: 초안 884개 → 검수본 905개
- 박스 차이(근사 대응): 추가 83, 삭제 62, 클래스 변경 4, 위치/크기 수정 16, 유지 802
- 기존 Train에서 교체할 노출 횟수: 349회 (고유 이미지 300장)
- 박스 차이는 IoU 기준 대응 통계로, 추가/삭제 개별 건수는 수정 정도에 따라 달라질 수 있음
- 원본 이미지·라벨, 고정 Validation/Test, CVAT annotation은 변경하지 않음

| 출처 | 이미지 | 변경된 이미지 |
| --- | ---: | ---: |
| addverb | 142 | 48 |
| loco | 109 | 45 |
| aihub | 49 | 16 |

| 클래스 | 최종 박스 |
| --- | ---: |
| AMR | 126 |
| cart | 376 |
| forklift | 91 |
| palletjack | 130 |
| person | 182 |

- 새 학습 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_coco_synthetic_mixed_reviewed300_v1\data.yaml`
