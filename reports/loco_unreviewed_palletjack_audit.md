# LOCO 미검수 `palletjack` 라벨 확인

확인일: 2026-09-23

## 확인 범위

- 대상: `loco_full_train_v2` Train의 **사람이 검수하지 않은** 1,861장(`audited_candidate_empty` 1,801장, `audited_auto_accept` 60장).
- 두 상태에서 `palletjack`으로 저장된 박스 **561개**를 원본 이미지 위에 표시하여 접촉시트 29장으로 확인했다. 의심 사례는 원본 해상도로 재확인했다.
- CVAT 검수본(`human_review_v1`, `human_review_v2`, 최근 Task 11~13)은 이번 판단에서 제외했다. 사용자는 검수본이 맞다고 확인했다.
- `candidate_empty`는 **cart/person 신규 후보가 없음**을 뜻한다. 해당 이미지에 남아 있는 LOCO의 기존 `pallet_truck` 계열 라벨까지 사람이 검수했다는 뜻이 아니다.

## 발견 사항

| 원인 | 확인된 잘못된 박스 | 예시 번호 |
| --- | ---: | --- |
| 바퀴 달린 철제 롤테이너를 `palletjack`으로 표시하거나 함께 둘러쌈 | 4 | 341, 342, 345, 346 |
| 상자 적재 카트를 `palletjack`으로 표시 | 2 | 521, 527 |
| **명확한 오류·박스 경계 오류 합계** | **6** | 서로 다른 이미지 4장 |

기존에 #144를 팔레트 오라벨로 적었으나, 사용자가 지적한 대로 하단에 운반차 일부가 보인다. #143~145처럼 운반차가 팔레트에 가린 경우는 이 목록에서 제외했다. #69, #137, #138도 화면만으로 운반차 부재를 확정하기 어려워 오류 수에서 제외했다. **팔레트 → 팔레트잭 오류가 확인됐다는 앞선 주장은 철회한다.**

[롤테이너 예시 #341](figures/loco_unreviewed_palletjack_audit/details/item_0341.jpg), [상자 카트 예시 #527](figures/loco_unreviewed_palletjack_audit/details/item_0527.jpg)은 별도로 남긴다. #561은 차량이 가려져 차종 판별이 어려워 확정 오류 수에서 제외했다. 위 6개는 확인된 최소 수이며, 모든 박스의 정밀 재라벨링을 완료했다는 뜻은 아니다.

현재 최종 5개 클래스에 `pallet`이 없으므로 팔레트만 있는 박스를 `palletjack`으로 유지하면 안 된다. 검수·수정 단계에서 해당 `palletjack` 박스를 제거하고, 실제 운반차가 일부 보이는 혼합 박스는 운반차 영역으로 다시 그려야 한다. 이는 **조치 제안**이며 이번 확인에서 학습 라벨이나 원본 이미지는 수정하지 않았다.

## 산출물

- 전체 561개 위치·파일 연결: `reports/figures/loco_unreviewed_palletjack_audit/manifest.csv`
- 오류·경계 문제 6개와 추가 확인 1개: `reports/figures/loco_unreviewed_palletjack_audit/flagged.csv`
- 전체 접촉시트: `reports/figures/loco_unreviewed_palletjack_audit/page_01.jpg` ~ `page_29.jpg`
- 의심 박스 원본 해상도: `reports/figures/loco_unreviewed_palletjack_audit/details/`
