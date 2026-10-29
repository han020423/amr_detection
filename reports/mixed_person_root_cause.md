# 실사+합성 혼합 모델의 Addverb person 하락 원인 분석

## 확인된 결과

- 두 모델의 선택 checkpoint를 동일 Addverb Validation 2,069장 및 Test 1,992장에 적용했다. 정답 person 박스는 각각 856개, 965개다.
- 공식 person mAP@50은 Validation에서 실사 단독 0.9029 → 혼합 0.8966으로 거의 같지만, Test에서는 0.6792 → 0.5635로 하락했다. Test Recall도 0.7855 → 0.7110이다.
- IoU 0.5·confidence 0.25 고정 진단에서 Test person TP는 764 → 624, FP는 451 → 345다. 혼합 모델이 무작정 오탐을 늘린 것이 아니라, 이 구간의 사람에 더 낮은 점수를 주거나 박스를 다르게 잡았다.
- 동일 정답 중 실사 단독만 맞힌 193박스(촬영 시각+카메라 키 54개)의 혼합 모델 상태는 낮은 person 신뢰도 159개, 위치 오차 21개, 유용한 후보 없음 13개, 다른 클래스로의 고신뢰도 혼동 0개다. 낮은 신뢰도 159개의 중앙값은 약 0.041이다.
- 같은 Test에서 혼합 모델의 confidence를 0.05로 낮춰도 TP 726 / FP 641로, 실사 단독 모델의 confidence 0.25 TP 764 / FP 451에 못 미친다. 임계값만 바꿔 해결하기 어렵다.

## 분할·장면 특성

- Test person 정답 965개 중 911개(94.4%)가 동일한 60초 촬영 구간에 있다. 실사 단독만 잡은 193개 중 189개(97.9%)도 그 구간에 있다. 색상·밝기 변형 및 연속 프레임이 있으므로 이를 독립 장면 911개로 해석하면 안 된다.
- 이미지 면적의 1% 미만인 작은 person은 Validation 37/856개(4.3%)이나 Test 289/965개(29.9%)다. Test에 작고 가려진 사람이 훨씬 많다.
- Validation 정답 856개 중 412개는 `frame_*` 계열, 444개는 촬영 시각+`camera*` 계열이다. Test 정답 965개는 전부 후자이며 camera1·camera3 비중이 높다. Validation에서 보인 거의 같은 person AP가 Test의 촬영 조건까지 대표하지 못한다.
- [예시 1](C:/Users/RND-001/prj/amr_detection/data/processed/final_five_no_pallet/addverb/images/23eff60c9b36_000669_1694032790409021854_camera1_png_jpg.rf.20b4b2e4d83f3a.jpg): 상자 뒤 사람이 정답으로 있으며 혼합 모델의 같은 위치 person 후보 IoU 0.85 / 신뢰도 0.016이다.
- [예시 2](C:/Users/RND-001/prj/amr_detection/data/processed/final_five_no_pallet/addverb/images/7307c3e26fb4_000056_1694032765874555588_camera3_png_jpg.rf.e55dcfbe0291ab.jpg): 작은·가려진 사람에 대해 혼합 모델은 높은 신뢰도 person 후보를 냈지만 정답과 IoU가 0.47로 0.5 기준에 못 미쳤다.

## 해석 및 다음 판단

- 확인된 직접 원인은 특정 Test 촬영 구간의 person 신뢰도 하락과 일부 위치 오차다. 합성 인물의 외형 차이가 원인일 가능성은 있으나, 이 비교만으로 인과관계를 확정할 수 없다.
- 앞서 제안한 합성 person 포함 이미지의 일괄 제외는 **보류**한다. Validation person mAP@50-95는 오히려 0.6004 → 0.6245로 올랐기 때문이다.
- 우선 촬영 구간별·객체 크기별 person 결과를 평가 기준으로 함께 보고, 다음 실험에서 동일 학습 step의 실사-only 대조군을 둬 합성 데이터 효과와 추가 계산량을 분리한다. 합성 person 포함 이미지를 제외하는 실험은 그 뒤에 한다.
- Test를 보고 checkpoint나 임계값을 다시 고르면 평가 누수가 된다. 운영 임계값은 Validation에서 정하고, 최종 현장 성능은 독립 촬영 장면으로 다시 확인해야 한다.

자세한 박스별 결과: [Validation 감사](C:/Users/RND-001/prj/amr_detection/reports/mixed_person_validation_audit.md), [Test 감사](C:/Users/RND-001/prj/amr_detection/reports/mixed_person_test_audit.md).
