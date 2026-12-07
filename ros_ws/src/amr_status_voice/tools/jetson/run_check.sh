#!/usr/bin/env bash
# 12/07 노드 v23 B′ 확인용(시험 폴더, 운영 아님): 노드와 재생기를 한 프로세스로. 도메인 87·localhost만.
#   bash run_check.sh <결과 폴더> <운행> <단계> [replay_check 인자...]
OUT=$1; RUN=$2; STAGE=$3; shift 3
H=$HOME/Desktop/llm_c30/sv_ws
export ROS_DOMAIN_ID=87 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST PYTHONPATH=$H/amr_status_voice:$PYTHONPATH
source /opt/ros/jazzy/setup.bash
mkdir -p "$OUT"
python3 -c "from amr_status_voice.replay import check_main; import sys; sys.argv[0]=\"replay_check\"; check_main()" --exp $H/exp --run $RUN --stage $STAGE --dump "$OUT/runs.jsonl" "$@" > "$OUT/check_${RUN}_${STAGE}.log" 2>&1
echo "exit $?"; tail -8 "$OUT/check_${RUN}_${STAGE}.log"
