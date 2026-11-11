#!/bin/bash
# 실제 amr 노드 시험(domain 62, 사용자 61과 분리): 기록 재생 → vision 노드(힌트 켬) → 가짜 Jetson·측정.
# 인자: 세션 이름, 초, 출력 json, [hints true/false]
SESSION=${1:-20261110_134056}; SECONDS_RUN=${2:-90}; OUT=${3:-/tmp/live_test.json}; HINTS=${4:-true}
source /opt/ros/jazzy/setup.bash
source ~/amr_vision_int8_wbf_rag_ws/install/setup.bash
export ROS_DOMAIN_ID=62
# WSL 미러 네트워크: VLM ros2_link_env.sh와 같은 방식(localhost 발견 + 같은 프로필, 읽기만), domain만 62
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export FASTRTPS_DEFAULT_PROFILES_FILE=~/vlm/.cache/ros2_link/fastdds_ethernet.xml FASTDDS_DEFAULT_PROFILES_FILE=~/vlm/.cache/ros2_link/fastdds_ethernet.xml
EXP=/mnt/c/Users/RND-001/prj/amr_detection/experiments/obstacle_cloud
PARAMS=/tmp/vision_live_test.yaml
sed -e "s/^    hints_enable: .*/    hints_enable: ${HINTS}/" -e "s/^    registry_enable: .*/    registry_enable: false/" \
    /mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml > $PARAMS
grep -E "^    (hints_enable|registry_enable|image_rotation_deg|obstacle_wall_margin_m|obstacle_person_exclude):" $PARAMS
setsid ros2 launch amr_vision vision.launch.py params_file:=$PARAMS detections_enable:=true > /tmp/live_vision.log 2>&1 &
VPID=$!
sleep 12
setsid python3 $EXP/replay_camera.py --session $SESSION --seconds $((SECONDS_RUN + 15)) > /tmp/live_replay.log 2>&1 &
RPID=$!
sleep 5
python3 $EXP/mock_jetson.py --seconds $SECONDS_RUN --out $OUT
kill -TERM -$RPID 2>/dev/null
kill -INT -$VPID 2>/dev/null; sleep 3; kill -TERM -$VPID 2>/dev/null; sleep 2
pkill -f vision_node 2>/dev/null
echo "--- vision log (끝)"; grep -v -E "^\s*$" /tmp/live_vision.log | tail -8
echo "--- replay"; cat /tmp/live_replay.log | tail -2
