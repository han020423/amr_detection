# VLM → ACS 데이터 계약 (요약)

2026-11-24 기준. 자세한 내용은 `prj/vlm/reports/ACS_이벤트_필드_2026-11-18.md`의 flat 형식.

## 전송

| 항목 | 내용 |
|---|---|
| 주소 | `POST http://192.168.0.177/api/acs/v1/vlm/events` (개발 서버) |
| 헤더 | `Content-Type: application/json`, `Authorization: Bearer <키>` |
| 단위 | 이벤트 1건 = 요청 1번 |
| 성공 | HTTP 2xx (새 이벤트 201, 중복 200) |
| 실패 | 이벤트를 저장해 두고 순서대로 다시 보냄 |
| 중복 | `delivery_id`가 같으면 같은 이벤트. 다시 보낼 때도 값이 같음 |
| 크기 | 사진이 있으면 약 0.75MB, 없으면 1KB 이하 |

기체: 리프트형 `HANA_AI` / `HA-AMR-001`, 컨베이어형 `HANA_AI` / `HA-AMR-002`

## 이벤트 종류

| `kind` | 언제 | 설명 문장 | 사진 |
|---|---|---|---|
| `blocked` | 앞길이 5초 이상 막힘 | 있으면 | 2장 |
| `blocked_detail` | 막힘에 대한 4B 설명이 나옴 | 있음 | 없음 |
| `still_blocked` | 막힘이 30초 더 이어질 때마다 | 없음 | 없음 |
| `cleared` | 막힘이 풀림 | 없음 | 없음 |
| `abnormal` | 4B가 이상 상황으로 판단 | 있음 | 2장 |

막힘 하나의 `blocked`·`blocked_detail`·`still_blocked`·`cleared`는 `event_id`가 같다.

## 필드 (모든 종류가 같은 15개, 값이 없으면 `null`)

| 필드 | 형식 | 내용 |
|---|---|---|
| `schema_version` | 정수 | 1 |
| `manufacturer` | 문자열 | `HANA_AI` |
| `serial_number` | 문자열 | 기체 번호 |
| `kind` | 문자열 | 이벤트 종류 |
| `event_id` | 문자열 | 막힘 `path-…`, 이상 `abn-…` |
| `delivery_id` | 문자열 | 전송 번호(중복 확인용) |
| `time` | 문자열 | 이벤트를 만든 시각(`+09:00`) |
| `stamp_ns` | 정수 | 사진을 찍은 시각(ns). 설명은 막힘보다 앞설 수 있음 |
| `see_ko` | 문자열 | 보이는 것 |
| `implication_ko` | 문자열 | 그래서 어떤 상황인지 |
| `situation_ko` | 문자열 | 움직임 등 지금 상태 |
| `expected` | 문자열 | `clears_soon`(곧 풀림) / `stays`(계속됨) / `unknown` |
| `target` | 객체 | `class_id`, `distance_m`. 막힘은 가장 가까운 막은 물체, 이상은 4B가 본 대상 |
| `image_png_b64` | 문자열 | 상자를 그린 사진(PNG, base64) |
| `image_raw_png_b64` | 문자열 | 원본 사진(PNG, base64) |

## 받는 쪽에서 알아둘 점

- `blocked_detail`은 `cleared`보다 늦게 올 수 있다. `event_id`로 같은 막힘에 붙인다.
- `abnormal`은 관련 막힘보다 먼저 올 수 있다.
- 목록은 `time` 기준으로 정렬한다.
- 위치(지도 좌표)는 없다.

## 예시 (`blocked_detail`)

```json
{
  "schema_version": 1,
  "manufacturer": "HANA_AI",
  "serial_number": "HA-AMR-001",
  "kind": "blocked_detail",
  "event_id": "path-c3539f91-2",
  "time": "2026-11-24T15:54:40.259+09:00",
  "stamp_ns": 1795503272930675016,
  "delivery_id": "1795503276087375000",
  "see_ko": "큰 흰색 기계, 케이블, 근처에 모니터",
  "implication_ko": "앞쪽에 장애물, 탐색 계획이 필요",
  "situation_ko": "정지된 배치, 움직임 감지 안 됨",
  "expected": "stays",
  "target": null,
  "image_png_b64": null,
  "image_raw_png_b64": null
}
```

## 확인 상태

| 항목 | 상태 |
|---|---|
| 저장(`abnormal`, `blocked`, `blocked_detail`, `cleared`) | 확인 |
| 사진 두 장, 한국어 문장 저장 | 확인 (11/23) |
| 중복 처리 | 확인 (11/24, `duplicate: true`) |
| ACS 화면 표시 | 확인 필요 |
| `still_blocked` 실제 전송 | 아직 안 함 |
| 4xx 응답 때 처리 | 정해야 함 (지금은 계속 다시 보내 뒤 이벤트가 밀림) |
