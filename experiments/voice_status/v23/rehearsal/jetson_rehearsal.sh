#!/bin/bash
# 12/07 리허설 젯슨 쪽: VLM(운영과 같은 jetson.launch, peer=노트북) 시작·정지 + 메모리·GPU 기록. 운영 설정 파일은 바꾸지 않음(결과만 시험 폴더).
#   start <결과 폴더> | stop
R=$2
if [ "$1" = start ]; then
  mkdir -p $R
  cd ~/Desktop/vlm
  setsid bash -c "source /opt/ros/jazzy/setup.bash && source ros2_install/setup.bash && exec ros2 launch vlm_bridge jetson.launch.py peer:=192.168.0.17 situation_enable:=true output_dir:=$R/vlm" > $R/vlm_launch.log 2>&1 < /dev/null & echo $! > ~/.reh_vlm.pid
  setsid tegrastats --interval 1000 --logfile $R/tegrastats.log > /dev/null 2>&1 < /dev/null & echo $! > ~/.reh_tegra.pid
  setsid bash -c "while true; do echo \$(date +%s) \$(grep MemAvailable /proc/meminfo | awk '{print \$2}'); sleep 1; done" > $R/memlog.txt 2>&1 < /dev/null & echo $! > ~/.reh_mem.pid
  for i in $(seq 1 60); do grep -q "ready\|Ready\|대기\|loaded" $R/vlm_launch.log 2>/dev/null && break; sleep 5; done
  tail -3 $R/vlm_launch.log; free -m | sed -n 2p
else
  for f in ~/.reh_vlm.pid ~/.reh_tegra.pid ~/.reh_mem.pid; do [ -f $f ] && kill -INT -- -$(cat $f) 2>/dev/null; done; sleep 15
  for f in ~/.reh_vlm.pid ~/.reh_tegra.pid ~/.reh_mem.pid; do [ -f $f ] && kill -TERM -- -$(cat $f) 2>/dev/null; rm -f $f; done; sleep 3
  tegrastats --stop 2>/dev/null; ps -eo pid,args | grep -i "jetson_\|vlm_bridge\|tegrastats" | grep -v grep || echo "VLM·기록 꺼짐"; free -m | sed -n 2p
fi
