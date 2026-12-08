#!/bin/bash
# 12/08 모델 성능 문서 측정 — 젯슨 쪽. 운영 파일은 바꾸지 않음(결과·시험 launch는 ~/amr_status_rehearsal_20261207/mdoc 아래).
#   rec_start <폴더> | rec_stop
#   vlm <both|2b|4b> <폴더>   : both=운영 jetson.launch(+situation), 2b=situation_enable:=false, 4b=시험 launch(운영 start()에서 jetson_vlm만 뺌)
#   vlm_stop
#   llm <17|4b> <폴더>        : 17=~/amr_status_llm/start.sh(1.7B, 0.26.0 서버), 4b=~/Desktop/llm_c30 4B INT4(같은 0.26.0 서버 파일 복사본)
#   llm_stop
#   guard <폴더> <MB>         : 남은 메모리가 MB 아래면 LLM 서버를 끔(경우 ⑦ 안전장치)
#   mem                        : 남은 메모리(MB)
B=~/amr_status_rehearsal_20261207/mdoc; mkdir -p $B
VLM=~/Desktop/vlm
mem() { echo $(( $(grep MemAvailable /proc/meminfo | awk '{print $2}') / 1024 )); }
case "$1" in
rec_start)
  mkdir -p $2
  setsid tegrastats --interval 1000 --logfile $2/tegrastats.log > /dev/null 2>&1 < /dev/null & echo $! > ~/.mdoc_tegra.pid
  setsid bash -c "while true; do echo \$(date +%s) \$(grep MemAvailable /proc/meminfo | awk '{print \$2}'); sleep 1; done" > $2/memlog.txt 2>&1 < /dev/null & echo $! > ~/.mdoc_mem.pid
  echo "rec $(mem)MB";;
rec_stop)
  for f in ~/.mdoc_tegra.pid ~/.mdoc_mem.pid ~/.mdoc_guard.pid; do [ -f $f ] && kill -TERM -- -$(cat $f) 2>/dev/null; rm -f $f; done
  tegrastats --stop 2>/dev/null; echo "rec stopped";;
vlm)
  mkdir -p $3; cd $VLM
  if [ "$2" = 4b ]; then
    LA="ros2 launch $B/vlm_no2b.launch.py role:=jetson query_set:=vlm_path detections_source:=objects objects_enable:=true category_once:=on"
  else
    LA="ros2 launch vlm_bridge jetson.launch.py"
  fi
  SIT=$([ "$2" = 2b ] && echo false || echo true)
  setsid bash -c "source /opt/ros/jazzy/setup.bash && source ros2_install/setup.bash && exec $LA peer:=192.168.0.17 situation_enable:=$SIT output_dir:=$3/vlm" > $3/vlm_launch.log 2>&1 < /dev/null & echo $! > ~/.mdoc_vlm.pid
  for i in $(seq 1 60); do grep -aq "ready\|Ready\|대기\|loaded" $3/vlm_launch.log 2>/dev/null && break; sleep 5; done
  sleep 30; echo "vlm $2 up $(mem)MB"; tail -2 $3/vlm_launch.log | cut -c1-160;;
vlm_stop)
  [ -f ~/.mdoc_vlm.pid ] && kill -INT -- -$(cat ~/.mdoc_vlm.pid) 2>/dev/null; sleep 15
  [ -f ~/.mdoc_vlm.pid ] && kill -TERM -- -$(cat ~/.mdoc_vlm.pid) 2>/dev/null; rm -f ~/.mdoc_vlm.pid; sleep 3
  echo "vlm stopped $(mem)MB";;
llm)
  if [ "$2" = 17 ]; then bash ~/amr_status_llm/start.sh > /dev/null
  else
    # 12/08 고침: 'cd && setsid … &'는 이 스크립트가 서버(자식)를 기다려 멈췄다 → 서브셸에서 띄우고 바로 돌아옴
    ( cd $VLM && PYTHONPATH=$VLM/.cache/video/python setsid $VLM/.venv-edgellm/bin/python ~/Desktop/llm_c30/sv_llm_server_v026.py --model ~/Desktop/llm_c30/models/Qwen3-4B-Instruct-2507_int4_awq --context-cache --listen 0.0.0.0:39511 > $3/llm4b.log 2>&1 < /dev/null & echo $! > ~/.mdoc_llm4b.pid )
    for i in $(seq 1 120); do grep -aq "LLM 서버 대기" $3/llm4b.log && break; grep -aq "Traceback\|Error" $3/llm4b.log && break; sleep 3; done
    tail -2 $3/llm4b.log | cut -c1-160
  fi
  sleep 5; echo "llm $2 up $(mem)MB";;
llm_stop)
  bash ~/amr_status_llm/stop.sh > /dev/null 2>&1
  [ -f ~/.mdoc_llm4b.pid ] && kill -TERM -- -$(cat ~/.mdoc_llm4b.pid) 2>/dev/null; rm -f ~/.mdoc_llm4b.pid; sleep 5
  echo "llm stopped $(mem)MB";;
guard)
  setsid bash -c "while true; do a=\$(( \$(grep MemAvailable /proc/meminfo | awk '{print \$2}') / 1024 )); if [ \$a -lt $3 ]; then echo \$(date +%s) GUARD \$a >> $2/guard.log; [ -f ~/.mdoc_llm4b.pid ] && kill -TERM -- -\$(cat ~/.mdoc_llm4b.pid); bash ~/amr_status_llm/stop.sh; break; fi; sleep 1; done" > /dev/null 2>&1 < /dev/null & echo $! > ~/.mdoc_guard.pid
  echo "guard <$3MB";;
mem) echo "$(mem)MB";;
procs) ps -eo args | grep -E "sv_llm|ros2 |tegrastats|jetson_vlm|jetson_objects|jetson_situation|MemAvailable /proc" | grep -v grep | wc -l;;
esac
