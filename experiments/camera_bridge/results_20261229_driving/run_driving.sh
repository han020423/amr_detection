#!/bin/bash
# 격리 통신(자기 lo만) 안에서: 가짜 주행 카메라(Cyclone) → 다리 노드(ros2 launch, Fast DDS) → 확인 도구(+객체탐지)
# 사용: run_driving.sh <이름> <초> <numba true|false> <flip 0|1> [drop] [vision]

NAME=$1; SECS=$2; NUMBA=$3; FLIP=$4; EXTRA="${5:-}"; VIS="${6:-}"
D=$(cd "$(dirname "$0")" && pwd)
source /opt/ros/jazzy/setup.bash; source $HOME/cb_bridge_ws/install/setup.bash
T=$HOME/cb_bridge_ws/src/amr_camera_bridge/tools
O=$HOME/cb_results4/$NAME; rm -rf $O; mkdir -p $O
REC=${REC:-$HOME/laptop_records/20261110_134056_826bc7bd}
CYC=$HOME/.cache/dds_cyc_20261222/root/opt/ros/jazzy
export ROS_DOMAIN_ID=31 ROS_HOME=$O/ros_home
unset FASTDDS_DEFAULT_PROFILES_FILE FASTRTPS_DEFAULT_PROFILES_FILE RMW_IMPLEMENTATION ROS_STATIC_PEERS AMR_FASTDDS_PROFILE
ip link set lo up
FLIPARG=""; ROT=0; [ "$FLIP" = 1 ] && FLIPARG="--flip" && ROT=180
DROP=""; [ "$EXTRA" = drop ] && DROP="--drop-depth-at 10 --drop-depth-s 4"
# 1) 가짜 주행 카메라: Cyclone, lo 전용(주행 slam-cyclonedds.xml, 도메인 31)
( export RMW_IMPLEMENTATION=rmw_cyclonedds_cpp CYCLONEDDS_URI=file://$HOME/.cache/dds_cyc_20261222/slam-cyclonedds.xml \
         LD_LIBRARY_PATH=$CYC/lib:$CYC/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH AMENT_PREFIX_PATH=$CYC:$AMENT_PREFIX_PATH
  exec python3 $T/fake_driving_camera.py --record $REC --limit 150 $FLIPARG $DROP --write-calibration $O/cal.json \
       --frames-log $O/frames.txt --seconds $((SECS + 12)) ) > $O/fake.log 2>&1 &
FAKE=$!
for i in $(seq 1 120); do grep -q "내기 시작" $O/fake.log && break; sleep 0.5; done
# 2) 다리 노드: launch가 Fast DDS 설정을 만듦(받는 버퍼 4MB)
NP=""; [ "$NUMBA" = true ] && NP=$HOME/cb_numba_path
( export PYTHONPATH=${NP:+$NP:}$PYTHONPATH
  exec ros2 launch amr_camera_bridge camera_bridge.launch.py source:=driving_topics domain_id:=31 rotate_deg:=$ROT \
       calibration_file:=$O/cal.json use_numba:=$NUMBA ) > $O/bridge.log 2>&1 &
BR=$!
# 3) 받는 쪽: VLM과 같은 모양 Fast DDS(받는 버퍼 기본값 + SHM)
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
       FASTDDS_DEFAULT_PROFILES_FILE=$D/vlm_like_fastdds.xml FASTRTPS_DEFAULT_PROFILES_FILE=$D/vlm_like_fastdds.xml
if [ "$VIS" = vision ]; then
  ( export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
    M=/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/models
    exec ros2 launch amr_vision vision.launch.py camera_prefix:=/ai/camera \
       params_file:=$HOME/cb_bridge_ws/install/amr_vision/share/amr_vision/config/vision.yaml \
       model_path:=$M/epoch22_int8_openvino_model coco_model_path:=$M/yolo11s_coco_int8_openvino_model \
       registry_enable:=false record_enable:=false ) > $O/vision.log 2>&1 &
  VP=$!
fi
sleep 4
BP=$(pgrep -f "lib/amr_camera_bridge/camera_bridge" | head -1)
read_cpu() { awk '{print $14+$15}' /proc/$1/stat; }
C0=$(read_cpu $BP); T0=$(date +%s.%N)
python3 $T/driving_check.py --seconds $SECS --warmup 3 --record $REC --limit 150 --frames-log $O/frames.txt ${VIS:+--vision} \
        --json-out $O/check.json > $O/check.log 2>&1
C1=$(read_cpu $BP); T1=$(date +%s.%N)
python3 -c "print('bridge_cpu_pct_one_core', round(($C1-$C0)/$(getconf CLK_TCK)/($T1-$T0)*100, 1))" | tee $O/cpu.txt
kill -INT $BR ${VP:-} 2>/dev/null; sleep 3; kill $FAKE 2>/dev/null; wait 2>/dev/null
echo "== $NAME done"
