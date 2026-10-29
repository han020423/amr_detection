# E4R clean cart 제외 데이터 재구성 결과

> 생성 시각: 2026-09-11T16:47:19+09:00  
> 상태: 데이터 준비·감사 완료, 학습 미실행

## 재구성 이유

- Addverb 배포본에 같은 원본의 색상·밝기 등 Roboflow 변형본이 대량 포함됨
- 기존 validation/test가 소수의 짧은 시간 block에 의존해 mAP@50 차이가 약 15%p 발생함
- LOCO는 인공 증강 중복은 없지만 연속 촬영 프레임과 pallet 편중이 큼

## Addverb 정제

- 입력 이미지: 21,107장
- source/시각 cluster 대표본: 4,876장
- 확실한 source key 추가 변형 제외: 15,805장
- 숫자·불명 이름에서 시각적으로 확인된 추가 변형 제외: 426장
- 시간 guard 제외 대표본: 992장
- 최종 Addverb: train 2,884 / valid 479 / test 521
- 촬영 block: 60초, split 경계 guard: 20초
- cart bbox 제거, cart-only 이미지는 음성 이미지로 유지

## LOCO 정제

- annotation 연결 이미지: 5,097장
- person 후보 제외: 1,566장
- 시간 대표 간격: 촬영 group별 5초 bin
- 통합 train 선별: 500장
- LOCO 전용 held-out: valid 483 / test 423
- LOCO valid/test는 통합 mAP에 섞지 않고 5개 annotation 클래스만 별도 평가

## 출력 및 검증

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\e4r_clean_cart_excluded`
- 통합 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\e4r_clean_cart_excluded\data.yaml`
- LOCO 보조 평가: `C:\Users\RND-001\prj\amr_detection\data\processed\e4r_clean_cart_excluded\loco_eval.yaml`
- Addverb source key 교차 split: 0
- Addverb 촬영 block 교차 split: 0
- Addverb 서로 다른 split의 최소 촬영시간 간격: 20.48초
- LOCO 촬영 group 교차 split: 0
- 출력 이미지-label 1:1 및 모든 YOLO class ID/좌표 범위 검증 완료
- 출력 이미지 5,290장의 SHA-256 정확 중복 0그룹, 교차 split 중복 0그룹
- 입력 이미지 수 재확인: Addverb 21,107장, LOCO 5,593장으로 원본 수량 유지
- 원본과 기존 processed 데이터 수정 없음, 출력 이미지는 독립 복사본
- 학습 미실행

## 통합 train 클래스 분포

| 클래스 | bbox | 비율 |
| --- | ---: | ---: |
| AMR | 423 | 2.69% |
| forklift | 1,754 | 11.14% |
| ladder | 168 | 1.07% |
| pallet | 6,198 | 39.35% |
| palletjack | 2,032 | 12.90% |
| person | 1,607 | 10.20% |
| stillage | 627 | 3.98% |
| small_load_carrier | 2,940 | 18.67% |

## 남은 한계

- Addverb 무증강 원본 표시가 없어 대표본은 시각적 중앙값 기준이며 진짜 원본을 보장하지 않음
- Addverb는 한 장소의 연속 촬영이므로 완전히 새로운 현장에 대한 external test는 별도 필요
- LOCO는 person 이외에도 Addverb 전용 클래스가 미라벨일 가능성이 있어 데이터셋별 평가를 분리함
- AI-Hub는 라벨 품질 검토 결과 이번 재구성에 포함하지 않음
