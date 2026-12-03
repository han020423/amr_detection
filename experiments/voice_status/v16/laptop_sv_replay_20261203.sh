#!/bin/bash
# 12/03 상태 안내 v16 젯슨 같이 돌리기: 11/27 name_replay_20261127.sh와 같은 재생(amr → IPC(headless, ACS 없음, path_block) → Jetson). 결과 폴더만 다름.
# 사용: sv_replay_20261203.sh <태그> <기록...>
TAG=$1; shift
GAL=~/vlm_gallery/gallery_20261127_neg
ROOTOUT=~/sv_replay_20261203/$TAG; mkdir -p $ROOTOUT
ENV="source ~/vlm_git/packaging/ipc/scripts/ipc_env.bash >/dev/null && source ~/amr_vision_int8_wbf_rag_ws/install/setup.bash"
stopg() { for p in "$@"; do kill -INT -- -$p 2>/dev/null; done; sleep 10; for p in "$@"; do kill -TERM -- -$p 2>/dev/null; done; sleep 3; }
for R in "$@"; do
  OUT=$ROOTOUT/$R; mkdir -p $OUT
  n=$(ls ~/amr_vision_records/${R}_*/*_scene.json | wc -l); secs=$((n+20))
  echo "$(date +%T) START $TAG $R n=$n" >> $ROOTOUT/runs.log
  setsid bash -c "$ENV && exec ros2 launch amr_vision vision.launch.py detections_enable:=true registry_enable:=false record_enable:=false" > $OUT/amr.log 2>&1 < /dev/null & B=$!
  sleep 8
  setsid bash -c "$ENV && exec ros2 launch vlm_bridge ipc.launch.py camera_source:=ros detections_enable:=true depth_enable:=true record_enable:=true headless:=true block_trigger:=path_block output_dir:=$OUT/ipc registry_path:=$GAL" > $OUT/ipc.log 2>&1 < /dev/null & C=$!
  sleep 12
  setsid bash -c "$ENV && exec python3 ~/amr_detection/experiments/obstacle_cloud/replay_camera.py --session $R --seconds $secs --fps 10" > $OUT/replay.log 2>&1 < /dev/null & A=$!
  while kill -0 $A 2>/dev/null; do sleep 2; done
  sleep 8
  stopg $C $B $A
  echo "$(date +%T) END $TAG $R" >> $ROOTOUT/runs.log
done
echo "$(date +%T) ALLDONE $TAG" >> $ROOTOUT/runs.log
