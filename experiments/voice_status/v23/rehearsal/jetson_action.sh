#!/bin/bash
# 12/09 구조 변경 A 리허설 젯슨 쪽. 운영 폴더(~/Desktop/vlm)는 바꾸지 않고 시험 폴더 install(vlm_bridge 사본 + llm 패치, amr_llm_msgs)을 덧씌워
# 운영과 같은 jetson.launch에 llm_enable:=true만 더해 띄운다. 모델·가상환경·설정은 project_root:=~/Desktop/vlm에서 읽는다.
#   start <결과 폴더> | stop | kill_llm(LLM 노드만 강제 종료) | status
T=~/amr_status_rehearsal_20261207/vlm_llm_action
R=$2
ENV="source /opt/ros/jazzy/setup.bash && source ~/Desktop/vlm/ros2_install/setup.bash && source $T/install/amr_llm_msgs/share/amr_llm_msgs/local_setup.bash && source $T/install/vlm_bridge/share/vlm_bridge/local_setup.bash"
mem() { echo $(( $(grep MemAvailable /proc/meminfo | awk '{print $2}') / 1024 )); }
case "$1" in
start)
  mkdir -p $R; echo "mem0 $(mem)MB"
  setsid tegrastats --interval 1000 --logfile $R/tegrastats.log > /dev/null 2>&1 < /dev/null & echo $! > ~/.a_tegra.pid
  setsid bash -c "while true; do echo \$(date +%s) \$(grep MemAvailable /proc/meminfo | awk '{print \$2}'); sleep 1; done" > $R/memlog.txt 2>&1 < /dev/null & echo $! > ~/.a_mem.pid
  cd ~/Desktop/vlm
  setsid bash -c "$ENV && exec ros2 launch vlm_bridge jetson.launch.py peer:=192.168.0.17 situation_enable:=true llm_enable:=true project_root:=/home/hana/Desktop/vlm" > $R/vlm_launch.log 2>&1 < /dev/null & echo $! > ~/.a_vlm.pid
  for i in $(seq 1 90); do grep -aq "VLM 준비됨" $R/vlm_launch.log && break; sleep 2; done
  for i in $(seq 1 90); do d=$(ls -td ~/Desktop/vlm/results/ipc_vlm/llm_* 2>/dev/null | head -1); [ -n "$d" ] && grep -q '"model"' $d/session.json 2>/dev/null && pgrep -f "jetson_llm.py --worker" > /dev/null && [ -s $d/model.log ] && break; sleep 2; done
  sleep 20; echo "llm dir $d"; echo "mem_up $(mem)MB"
  grep -a "MODEL_READY\|SITUATION_READY\|VLM 준비됨\|jetson_llm\|ERROR\|Traceback" $R/vlm_launch.log | cut -c1-160 | head -12;;
kill_llm)
  P=$(pgrep -f "jetson_llm.py --model\|lib/vlm_bridge/jetson_llm.py" | head -1); echo "kill -9 jetson_llm $P"; pkill -9 -f "jetson_llm.py"; sleep 1
  pgrep -fa "jetson_vlm.py|jetson_situation.py|jetson_objects.py" | cut -c1-80;;
status)
  pgrep -fa "jetson_vlm.py|jetson_situation.py|jetson_objects.py|jetson_llm.py|ros2 launch" | cut -c1-100; echo "mem $(mem)MB";;
stop)
  [ -f ~/.a_vlm.pid ] && kill -INT -- -$(cat ~/.a_vlm.pid) 2>/dev/null; sleep 15
  [ -f ~/.a_vlm.pid ] && kill -TERM -- -$(cat ~/.a_vlm.pid) 2>/dev/null; sleep 3
  for f in ~/.a_tegra.pid ~/.a_mem.pid; do [ -f $f ] && kill -TERM -- -$(cat $f) 2>/dev/null; done
  rm -f ~/.a_vlm.pid ~/.a_tegra.pid ~/.a_mem.pid; tegrastats --stop 2>/dev/null
  pgrep -fa "jetson_vlm|jetson_situation|jetson_objects|jetson_llm|jetson_thermal|tegrastats|ros2 launch" | grep -v pgrep || echo "모두 꺼짐"; echo "mem $(mem)MB";;
esac
