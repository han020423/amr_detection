# AMR-02 IPC AI 실행 환경. 지금 쓰는 명령 앞의 unset·source 줄을 묶음별로 모은 것(source로 불러 씀).
#
#   source ai_env.bash vision     # 다리 노드·객체탐지: VLM 통신 설정(~/.bashrc와 같음) + 객체탐지 ws
#   source ai_env.bash vlm        # VLM: 객체탐지 ws + VLM ipc_env.bash, VLM 폴더로 cd
#   source ai_env.bash voice      # 상태 안내·음성: 상태 안내 ws (통신 설정은 launch가 노드마다 만듦)
#   source ai_env.bash voice_dds  # 안내 문장 보기·녹화: 상태 안내 ws + 상태 안내와 같은 Fast DDS 설정(제어 토픽도 받음)
#   source ai_env.bash acs        # 가짜 ACS: VLM 폴더로 cd
#
# 경로: AI_VISION_WS(기본 ~/Desktop/amr/amr_vision_int8_wbf_rag_ws), AI_VOICE_WS(~/ai_status_voice_ws), AI_VLM_DIR(~/Desktop/amr/vlm)
# 도메인: AI_ROS_DOMAIN_ID(기본 61, AMR-01은 31). vision·vlm은 VLM 환경을 부른 뒤 이 값으로 덮고, voice_dds도 이 값을 쓴다.
# 상태 안내 Fast DDS 설정 파일은 상태 안내 launch가 켤 때 만든다: ${ROS_HOME:-~/.ros}/ai_status_voice/fastdds_ai_status_voice.xml
_ai_group="${1:-}"
AI_VISION_WS="${AI_VISION_WS:-$HOME/Desktop/amr/amr_vision_int8_wbf_rag_ws}"
AI_VOICE_WS="${AI_VOICE_WS:-$HOME/ai_status_voice_ws}"
AI_VLM_DIR="${AI_VLM_DIR:-$HOME/Desktop/amr/vlm}"
AI_ROS_DOMAIN_ID="${AI_ROS_DOMAIN_ID:-61}"
_ai_fail() { echo "ai_env.bash $_ai_group: $*" >&2; unset _ai_group; return 1; }

unset CYCLONEDDS_URI
source /opt/ros/jazzy/setup.bash || _ai_fail "/opt/ros/jazzy/setup.bash 없음" || return 1
case "$_ai_group" in
  vision)
    source "$AI_VLM_DIR/scripts/ipc_env.bash" || _ai_fail "VLM ipc_env.bash 실패($AI_VLM_DIR)" || return 1
    source "$AI_VISION_WS/install/setup.bash" || _ai_fail "객체탐지 ws 없음($AI_VISION_WS)" || return 1
    export ROS_DOMAIN_ID="$AI_ROS_DOMAIN_ID" VLM_ROS_DOMAIN_ID="$AI_ROS_DOMAIN_ID" ;;
  vlm)
    source "$AI_VISION_WS/install/setup.bash" || _ai_fail "객체탐지 ws 없음($AI_VISION_WS)" || return 1
    source "$AI_VLM_DIR/scripts/ipc_env.bash" || _ai_fail "VLM ipc_env.bash 실패($AI_VLM_DIR)" || return 1
    export ROS_DOMAIN_ID="$AI_ROS_DOMAIN_ID" VLM_ROS_DOMAIN_ID="$AI_ROS_DOMAIN_ID"
    cd "$AI_VLM_DIR" || _ai_fail "VLM 폴더 없음" || return 1 ;;
  voice)
    source "$AI_VOICE_WS/install/setup.bash" || _ai_fail "상태 안내 ws 없음($AI_VOICE_WS)" || return 1 ;;
  voice_dds)
    source "$AI_VOICE_WS/install/setup.bash" || _ai_fail "상태 안내 ws 없음($AI_VOICE_WS)" || return 1
    _ai_xml="${ROS_HOME:-$HOME/.ros}/ai_status_voice/fastdds_ai_status_voice.xml"
    [[ -f "$_ai_xml" ]] || _ai_fail "상태 안내 통신 설정 없음($_ai_xml): 상태 안내를 한 번 켜면 생김" || return 1
    export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID="$AI_ROS_DOMAIN_ID" ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT ROS_STATIC_PEERS= \
           FASTDDS_DEFAULT_PROFILES_FILE="$_ai_xml" FASTRTPS_DEFAULT_PROFILES_FILE="$_ai_xml"
    unset _ai_xml ;;
  acs)
    cd "$AI_VLM_DIR" || _ai_fail "VLM 폴더 없음($AI_VLM_DIR)" || return 1 ;;
  *) _ai_fail "묶음 이름: vision / vlm / voice / voice_dds / acs" || return 1 ;;
esac
unset _ai_group
unset -f _ai_fail
