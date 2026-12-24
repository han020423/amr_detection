# amr_ai_bringup

AMR-02 IPC AI 쪽을 launch 하나로 켠다(다리 노드 → 객체탐지 → 가짜 ACS → VLM → 상태 안내·음성 → 녹화, 안내 문장 보기).
제어(라이다·CAN·바퀴·제어 프로그램)는 켜지도 끄지도 않는다.

```bash
ros2 launch amr_ai_bringup amr02_ai.launch.py                     # 기본
ros2 launch amr_ai_bringup amr02_ai.launch.py record:=true        # 녹화판
ros2 launch amr_ai_bringup amr02_ai.launch.py show_window:=true   # 화면판
```

| 인자 | 기본 | 뜻 |
|---|---|---|
| acs | mock | mock = 가짜 ACS(127.0.0.1:18080), real = 실제 ACS, off = 안 보냄 |
| record | false | ros2 bag 녹화(~/bags/amr02_ai_<월일_시분초>, 영상 빼고) |
| vlm_record | false | VLM 사진·결과 저장(VLM record_enable) |
| tts | true | 음성 |
| show_window | false | 객체탐지 창·VLM 창 |

- 묶음마다 지금 쓰는 터미널 명령을 그대로 `bash -c 'source ai_env.bash <환경>; exec <명령>'` 자식 프로세스로 켠다.
  있는 launch(amr_camera_bridge·amr_vision·vlm_bridge·amr_status_voice)는 고치지 않고 부른다. 통신 설정은 묶음마다 따로다.
- `scripts/ai_env.bash`: 명령 앞의 unset·source 줄 모음. 터미널에서 직접 `source .../ai_env.bash vision`처럼 써도 된다.
- 화면: 안내 문장, 묶음이 꺼진 알림(로그 끝 3줄), 로그 속 오류 줄. 나머지는 `~/ai_logs/<시각>/<묶음>.log`, 켠 명령은 `plan.txt`.
- Ctrl+C 한 번이면 모두 끈다.
