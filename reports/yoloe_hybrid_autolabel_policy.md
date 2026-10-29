# Seed YOLO + YOLOE 혼합 자동 라벨링 적용

> 2026-09-16, 다음 AI-Hub 자동 라벨 후보부터 적용

## 적용 방식

- 기본 후보: 검수 확정 1,050장으로 갱신한 최종 6-class Seed v2 모델
- 보완 후보: YOLOE-26S visual prompt의 `cart`, `forklift`, `person`
- 미사용 YOLOE 클래스: `AMR`, `pallet`, `palletjack`
- YOLOE confidence 하한: 클래스별 0.25
- 중복 우선순위: AI-Hub 원본 person > Seed 모델 > YOLOE
- 모든 후보 상태: `needs_review`, CVAT 사람 검수 전 학습 정답으로 사용 금지

이번 AI-Hub 450장 교차 평가에서 YOLOE mAP@50은 cart 0.3386,
forklift 0.4223, person 0.7186이었다. pallet 0.0948과 palletjack 0.0505는
낮았고 AMR은 양성 정답이 없어 평가할 수 없었으므로 YOLOE 보완 대상에서
제외했다. 후보 출처는 `final_six_seed_v2`와 `yoloe26s_visual_prompt`로 각각
기록해 다음 CVAT 검수 후 모델별 승인·삭제 비율을 비교할 수 있다.

## Visual prompt

- reference 이미지: 568장
- AI-Hub 사람 검수 확정본: 450장
- Addverb 클래스 균형 표본: 118장
- reference annotation: AMR 40, cart 170, forklift 93, pallet 1,141,
  palletjack 52, person 213개
- embedding: `data/processed/yoloe_final_six_prompt/yoloe26s_final_six_visual_prompt.npz`

## 동작 점검

Seed v2로 설정을 교체한 뒤 AI-Hub 미검수 이미지 8장으로 혼합 추론 smoke
test를 다시 수행했다. 최종 후보 6개는 모두 Seed v2 후보였고, 이 소표본에서는
YOLOE 단독 보완 후보가 없었다. Seed v2와 YOLOE를 함께 불러오는 경로, 후보
병합, 출처 기록은 오류 없이 완료됐다. 원본 데이터와 기존 후보 v1은 수정하지
않았다.

## 실행 파일

- prompt 생성: `scripts/prepare_yoloe_final_six_prompt.py`
- 혼합 후보 생성: `scripts/generate_aihub_full_candidates.py`
- 설정: `configs/taxonomy_addverb_v2_no_ladder.yaml`

다음 전체 후보 생성의 기본 출력은 기존 v1을 덮어쓰지 않는
`data/processed/final_six_class/aihub_full_candidates_v2_hybrid`이다.
