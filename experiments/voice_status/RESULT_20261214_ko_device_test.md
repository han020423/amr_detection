# 한국어 번역 실제 구성 테스트 (12/14, 노트북 IPC 역할 + 젯슨, 20분)

결론: **실제 운영 구성(젯슨 Edge-LLM 1.7B + 노트북 ft3 번역)에서 LLM 영어 문장 170개가 모두 번역됐고 번역 검사에 걸린 것 0, 이상 출력 0.**
`<think>`는 젯슨에서 나오지 않았다(생성 토큰 9~62, 실패 0/195). 안내 시간은 12/09 0.27.0과 같은 수준이고 번역이 더한 시간은 주변 약 29 ms.
코드는 고치지 않았다(main 3513040 그대로). 다운로드 없음: ctranslate2 4.9.0·sentencepiece 0.2.2는 VLM이 깔아 둔 `~/vlm_git/.pylib/translate`를 PYTHONPATH로 씀.

## 구성
- 노트북(amr@192.168.0.17): `~/amr_status_voice_ws`를 main 3513040(0.28.0 + amr_llm_msgs)로 빌드(이전 것은 `~/amr_status_voice_ws_backup_20261214_before_ko`).
  ft3 모델은 `~/amr_status_voice/models/quickmt_en_ko_voice_ft3_20261214`(해시 같음). 설정 status_voice_amr.yaml(ros_action) + `ko.translate_model` + 리프트형.
  실행 `~/amr_status_voice_rehearsal/laptop_test_ko.sh run ko_1214 1200`(12/07 스크립트 사본에 번역 설정만 더함), 녹화 재생 10번 + 가짜 AMR 시나리오 1200초.
  `/amr/voice/text_plain_ko`는 기록기 사본(rec_ko.py)으로 따로 기록(시작 169초 뒤부터).
- 젯슨(hana@192.168.0.26): 운영 폴더 그대로 `jetson.launch.py peer:=192.168.0.17 situation_enable:=true llm_enable:=true`(시험 폴더 스크립트 jetson_test_ko.sh), 끝나고 SIGINT→SIGTERM, 남은 노드 0.

## 1. 한국어
| 토픽 | 나간 수 | 영어 LLM | 그중 번역(translate) | 틀(template) | 검사 걸림 |
|---|---|---|---|---|---|
| 주변 /amr/voice/text | 23 | 22 | 22 | 1(영어도 틀: 리프트 이상) | 0 |
| 관제 /amr/status/text | 491 | 145 | 145 | 346(영어도 틀) | 0 |
| 요약 /amr/status/summary | 3 | 3 | 3 | 0 | 0 |
- text_plain_ko 17개 = 같은 구간 주변 JSON 17개, 글 모두 같음.
- 판정(내 판단): 주변 23개 모두 맞음, 관제 표본 20 모두 맞음, 요약 3 모두 맞음. 주변 문장 종류는 7가지(출발·사람/장애물/키오스크 정지·도착·리프트 올림/내림).

| 영어(주변, 대표) | 한국어(ft3) |
|---|---|
| The robot is starting to move, please stay clear of its path. | 로봇이 출발하니 길에서 비켜 주세요. |
| The robot has stopped because a person is in front, please step aside. | 앞에 사람이 있어 멈췄습니다. 비켜 주세요. |
| The robot has stopped because a kiosk is in front, please step aside. | 앞에 키오스크가 있어 멈췄습니다. 비켜 주세요. |
| The robot has stopped because an obstacle is in front, please step aside. | 앞에 장애물이 있어 멈췄습니다. 비켜 주세요. |
| The robot has arrived at its destination. | 로봇이 목적지에 도착했습니다. |
| The lift is going up, please stay clear. | 리프트가 올라가는 중이니 떨어져 주세요. |
| The lift is going down, please stay clear. | 리프트가 내려가는 중이니 떨어져 주세요. |
| The lift has a problem, please keep away.(틀) | 리프트에 이상이 있으니 가까이 오지 마세요.(틀) |
관제 표본 20·요약 3 전체: results/ko_1214/ko.json(status_sample), 분석 v23/rehearsal/analyze_ko.py.

## 2. 이상 출력
영어·한국어 모든 토픽에서 `<think>`·빈 답·너무 짧음·끝맺음 없음·허용 밖 기호 0(analyze_ko.py). 젯슨 LLM 요청 195, 실패 0, 생성 토큰 9~62.

## 3. 시간 (앞 1160초, 노드 안 줄 대기 = 안내 요청 → 말함, 12/09 "정지 안내 중앙 1.32초"와 같은 재기)
| | 12/09 0.27.0 | 12/14 번역 켬 |
|---|---|---|
| 주변 안내 수 | 19 | 20 |
| 대기 중앙·최대 | 1.10·5.8초 | 1.05·4.7초 |
| ≤1.5초 | 14/19 | 14/20 |
| 사람·장애물 정지 안내 중앙 | 1.70초(6건) | 1.90초(7건) |
| 관제 LLM 끝-시작 중앙·p90 | — | 1.7·2.7초 |
| 관제 요청/30분 | 257 | 272 |
- 번역이 더한 시간(노트북 CPU, 스레드 2, 이번 영어 문장 다시 번역): 주변 평균 29 ms(최대 37), 관제 63 ms(p90 74, 최대 148), 요약 95 ms. 노드 판단 간격 최대 0.18초.
- 정지 안내 늦은 2건(4.4·4.7초)은 895~907초 정지가 장애물→키오스크→사람으로 세 번 바뀐 구간(종류가 바뀔 때마다 새 안내).
- 주의: 이번 노트북은 가짜 AMR 시나리오 시계가 벽시계보다 약 3.6% 빨라 analyze_reh.py의 벽시계 맞춤(lat_s)이 뒤쪽 4건을 "빠짐"으로 셌다. 배율로 맞추면 18개 사건 모두 안내가 있다. 그래서 위 표는 노드 안 대기(wait_s)로 비교했다.

## 4. 젯슨·노트북
| | 12/09 | 12/14 |
|---|---|---|
| 젯슨 남은 메모리 최소 | 2.08 GB | 2.09 GB ✓(≥1GB) |
| VLM 4B 배수(기준 s0 대비) | 1.09 | 1.11 ✓(≤1.3) |
| 젯슨 GPU 평균 | — | 59% |
- 노트북 CPU에서 번역 때문에 늦어진 흔적 없음(위 판단 간격·번역 ms).

## 남긴 것
- 노트북: `~/amr_status_voice_ws` 0.28.0(백업 있음), 모델 `~/amr_status_voice/models/...ft3_20261214`, 시험 스크립트 `laptop_test_ko.sh`·`rec_ko.py`, 결과 `~/amr_status_voice_rehearsal/ko_1214`.
- 젯슨: 시험 스크립트 `~/amr_status_rehearsal_20261207/jetson_test_ko.sh`, 결과 `ko_1214`, LLM 기록 `~/Desktop/vlm/results/ipc_vlm/llm_20261214_134528_884844`(12/09와 같이 운영 results 아래 생김). 운영 파일 바꾸지 않음.
