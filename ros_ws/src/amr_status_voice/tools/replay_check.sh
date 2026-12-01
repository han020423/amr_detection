#!/usr/bin/env bash
# 재생 비교 시험: 노드와 재생기를 한 프로세스에서 돌린다(개발 PC WSL은 Hyper-V 방화벽이 도메인 61만 열어 둠).
#   bash tools/replay_check.sh <결과 폴더> <운행 R1|R2> <단계 A|B|C|E|F|A_stream|A_latched> [replay_check 추가 인자...]
OUT=$1; RUN=$2; STAGE=$3; shift 3
EXP=$(cd "$(dirname "$0")/../../../.." && pwd)/experiments/voice_status
export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-79} ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
source /opt/ros/jazzy/setup.bash
source ~/amr_status_voice_ws/install/setup.bash
mkdir -p "$OUT"
ros2 run amr_status_voice replay_check --exp "$EXP" --run $RUN --stage $STAGE --dump "$OUT/runs.jsonl" "$@" > "$OUT/check_${RUN}_${STAGE}.log" 2>&1
tail -2 "$OUT/check_${RUN}_${STAGE}.log"
