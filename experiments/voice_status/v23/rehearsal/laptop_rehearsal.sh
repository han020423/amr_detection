#!/bin/bash
# 12/07 실제 배치 리허설(5번) 노트북(IPC 역할) 실행. 운영 파일은 바꾸지 않음(새 폴더 ~/amr_status_voice_rehearsal, ~/amr_status_voice_ws만).
#   base <결과> <카메라 재생 수>        : AI만(amr vision → ipc headless, path_block) + 녹화 재생(100초 간격) — LLM·노드 없는 기준
#   run  <결과> <초> [가짜 AMR 인자...]  : AI + 상태 안내 노드(설정 status_voice_amr.yaml, 리프트형) + 출력 기록 + 가짜 AMR + 녹화 재생(시나리오 시각)
#   환경 변수 OPTS(12/07 고침): 1 사람 디바운스+최소 간격 5초, 2 AI 노드 rosout 따로, 3 주변 안내 줄 맨 앞. 예: OPTS=123
REH=~/amr_status_voice_rehearsal; GAL=~/vlm_gallery/gallery_20261127_neg
OSED=""
case "$OPTS" in *1*) OSED="$OSED; s#      people_debounce: false#      people_debounce: true#; s#      min_interval_s: 0.0#      min_interval_s: 5.0#";; esac
case "$OPTS" in *2*) OSED="$OSED; s#      ai_rosout_separate: false#      ai_rosout_separate: true#";; esac
case "$OPTS" in *3*) OSED="$OSED; s#      voice_first: false#      voice_first: true#";; esac
[ "$NOLLM" = 1 ] && OSED="$OSED; s#      backend: jetson_edge_llm#      backend: none#"  # 12/08 모델 문서: VLM만 켠 경우(노드는 틀 문장만)
MODE=$1; OUT=$2; ARG=$3; shift 3
mkdir -p $OUT
ENV="source ~/vlm_git/packaging/ipc/scripts/ipc_env.bash >/dev/null && source ~/amr_vision_int8_wbf_rag_ws/install/setup.bash && source ~/amr_status_voice_ws/install/setup.bash"
log() { echo "$(date +%s.%N | cut -c1-14) $*" >> $OUT/runs.log; }
PIDS=()
start() { local name=$1; shift; setsid bash -c "$ENV && exec $*" > $OUT/$name.log 2>&1 < /dev/null & PIDS+=($!); log "START $name pid=$!"; }
stopall() { for p in "${PIDS[@]}"; do kill -INT -- -$p 2>/dev/null; done; sleep 12; for p in "${PIDS[@]}"; do kill -TERM -- -$p 2>/dev/null; done; sleep 3; log STOPPED; }
trap stopall EXIT
log "BEGIN $MODE $ARG $*"
start amr ros2 launch amr_vision vision.launch.py detections_enable:=true registry_enable:=false record_enable:=false
sleep 8
start ipc ros2 launch vlm_bridge ipc.launch.py camera_source:=ros detections_enable:=true depth_enable:=true record_enable:=true headless:=true block_trigger:=path_block output_dir:=$OUT/ipc registry_path:=$GAL
sleep 12
cam() { setsid bash -c "$ENV && exec python3 ~/amr_detection/experiments/obstacle_cloud/replay_camera.py --session $1 --seconds 96 --fps 10" > $OUT/cam_$2.log 2>&1 < /dev/null & log "CAM $2 $1 pid=$!"; }
if [ "$MODE" = base ]; then
  T0=$(date +%s.%N); echo $T0 > $OUT/t0.txt; log "T0 $T0"
  for k in $(seq 0 $((ARG-1))); do
    R=$([ $((k%2)) = 0 ] && echo 20261125_155329 || echo 20261125_155630)
    W=$(python3 -c "import time;print(max(0,$T0+10+100*$k-time.time()))"); sleep $W; cam $R $k
  done
  sleep 100
else
  sed "s#    dump_path: \"\"#    dump_path: \"$OUT/node_runs.jsonl\"#; s#    lift_present: false .*#    lift_present: true#$OSED" ~/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/config/status_voice_amr.yaml > $OUT/status_voice_amr_reh.yaml
  start node ros2 launch amr_status_voice status_voice.launch.py config:=$OUT/status_voice_amr_reh.yaml
  start rec python3 ~/amr_status_voice_ws/src/amr_status_voice/tools/record_outputs.py $OUT/outputs.jsonl
  sleep 5
  start fake ros2 run amr_status_voice replay --exp $REH/exp --scen-file $REH/exp/v23/scen_rehearsal.py --run REH --stage A --mode realtime --until $ARG \
    --exclude /amr/vision/detections,/vlm_live/situation --window /amr/vision/detections@925-980 --t0-file $OUT/t0.txt "$@"
  while [ ! -s $OUT/t0.txt ]; do sleep 0.2; done
  T0=$(cat $OUT/t0.txt); log "T0 $T0"
  python3 -c "
import sys; sys.path.insert(0,'$REH/exp/v23'); import scen_rehearsal as S
for t,r in S.CAM_STARTS:
    if t + 96 <= $ARG + 5: print(t, r)" > $OUT/cam_plan.txt
  k=0; while read T R; do
    W=$(python3 -c "import time;print(max(0,$T0+$T-time.time()))"); sleep $W; cam $R $k; k=$((k+1))
  done < $OUT/cam_plan.txt
  FAKE=${PIDS[4]}; while kill -0 $FAKE 2>/dev/null; do sleep 2; done
  sleep 20
fi
log END
