#!/bin/bash
# 12/08 모델 성능 문서 측정 — 개발 PC 조율. 경우마다: 남은 실행기 0 확인 → 젯슨 기록 → 모델 올림(메모리 기록) → 노트북 10분 → 내림.
#   bash run_cases.sh <기록 파일> <경우...>   경우 = 이름:vlm:llm (vlm none|2b|4b|both, llm none|17|4b)
L=$1; shift
echo $$ > "$(dirname "$L")/run_cases.pid"  # 멈출 때 이 PID를 직접 kill(실행기 겹침 방지)
LAP="ssh -o BatchMode=yes -o ConnectTimeout=10 amr@192.168.0.17"
JET="ssh -o BatchMode=yes -o ConnectTimeout=10 hana@192.168.0.26"
JS='bash ~/amr_status_rehearsal_20261207/mdoc/jetson_mdoc.sh'
JB=/home/hana/amr_status_rehearsal_20261207/mdoc
log() { echo "$(date +%T) $*" | tee -a $L; }
for C in "$@"; do
  IFS=: read N V M <<< "$C"
  lp=$($LAP 'ps -eo args | grep -E "laptop_rehearsal|ros2|replay|status_voice|ipc_vlm" | grep -v grep | wc -l')
  jp=$($JET "$JS procs")
  if [ "$lp" != 0 ] || [ "$jp" != 0 ]; then log "ABORT $N: 남은 실행기 노트북 $lp 젯슨 $jp"; exit 1; fi
  log "CASE $N vlm=$V llm=$M"
  log "$($JET "$JS rec_start $JB/$N")"
  sleep 10
  log "mem0 $($JET "$JS mem")"
  [ "$V" != none ] && log "$($JET "$JS vlm $V $JB/$N" | tr '\n' ' ')"
  [ "$M" = 4b ] && [ "$V" != none ] && log "$($JET "$JS guard $JB/$N 300")"
  [ "$M" != none ] && log "$($JET "$JS llm $M $JB/$N" | tr '\n' ' ')"
  log "mem_up $($JET "$JS mem")"
  NL=$([ "$M" = none ] && echo 1 || echo 0)
  O=/home/amr/amr_status_voice_rehearsal/md_$N
  $LAP "rm -rf $O; NOLLM=$NL nohup bash ~/amr_status_voice_rehearsal/laptop_rehearsal.sh run $O 600 > ~/amr_status_voice_rehearsal/md_$N.out 2>&1 < /dev/null &"
  bad=0
  while true; do
    sleep 20
    r=$($LAP "grep -c STOPPED $O/runs.log 2>/dev/null || echo 0" 2>/dev/null | head -1)
    if [ -z "$r" ]; then bad=$((bad+20)); [ $bad -ge 90 ] && { log "DISCONNECTED $N"; exit 1; }; continue; fi
    bad=0; [ "$r" -ge 1 ] && break
  done
  log "lap done $N $($LAP "grep -c START $O/runs.log") starts"
  log "$($JET "$JS llm_stop; $JS vlm_stop; $JS rec_stop" | tr '\n' ' ')"
  sleep 5
done
log ALL_DONE
