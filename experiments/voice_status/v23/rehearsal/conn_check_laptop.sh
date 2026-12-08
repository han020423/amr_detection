#!/bin/bash
# 12/08 ① 실제 확인(노트북 쪽). 서버 끄고 켜기는 개발 PC가 한다.
#   A: 노드 클라이언트(ServerLLM)로 5초마다 요청 100초 — 그동안 개발 PC가 서버 재시작 → 재접속 확인(A.txt)
#   B: 노드1 접속 → kill -STOP(소켓 열린 채 무응답) → 노드2 시작해 바로 접속되는지 → 노드1 kill -9
O=~/amr_status_voice_rehearsal/v26_conn; mkdir -p $O
ENV="source ~/vlm_git/packaging/ipc/scripts/ipc_env.bash >/dev/null && source ~/amr_status_voice_ws/install/setup.bash"
ts() { date +%T.%N | cut -c1-12; }
if [ "$1" = A ]; then
bash -c "$ENV && python3 - " > $O/A.txt 2>&1 <<'EOF'
import time
from amr_status_voice.llm_backends import ServerLLM
c = ServerLLM('192.168.0.26:39511', log=print, timeout_s=60)
def ask(tag):
    t = time.time()
    try:
        r = c.chat('Answer briefly.', 'Say ok.', 4)[0]
        print(time.strftime('%T'), tag, 'OK', repr(r[:20]), round(time.time() - t, 2), 's reconnects', c.reconnects, flush=True)
    except Exception as e:
        print(time.strftime('%T'), tag, 'FAIL', type(e).__name__, str(e)[:60], round(time.time() - t, 2), 's', flush=True)
ask('before')
for i in range(30):
    time.sleep(5)
    ask(f'try{i}')
EOF
exit
fi
CFG=~/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/config/status_voice_amr.yaml
echo "$(ts) B: 노드1 시작" | tee -a $O/log
setsid bash -c "$ENV && exec ros2 run amr_status_voice status_voice_node --ros-args --params-file $CFG -p lift_present:=true" > $O/node1.log 2>&1 < /dev/null &
until grep -aq "LLM:" $O/node1.log; do sleep 0.5; done
P1=$(pgrep -f "status_voice_node --ros-args" | head -1)
echo "$(ts) B: 노드1 접속됨 pid=$P1: $(grep -a 'LLM:' $O/node1.log | sed 's/.*LLM: //' | cut -c1-40)" | tee -a $O/log
kill -STOP $P1; echo "$(ts) B: 노드1 멈춤(kill -STOP, 소켓 열린 채)" | tee -a $O/log
sleep 3
echo "$(ts) B: 노드2 시작" | tee -a $O/log
T0=$(date +%s.%N)
setsid bash -c "$ENV && exec ros2 run amr_status_voice status_voice_node --ros-args --params-file $CFG -p lift_present:=true" > $O/node2.log 2>&1 < /dev/null &
until grep -aq "LLM:" $O/node2.log; do sleep 0.2; done
echo "$(ts) B: 노드2 접속 $(python3 -c "import time;print(round(time.time()-$T0,1))")초(ROS 시작 포함): $(grep -a 'LLM:' $O/node2.log | sed 's/.*LLM: //' | cut -c1-40)" | tee -a $O/log
kill -9 $P1; echo "$(ts) B: 노드1 강제 종료(kill -9)" | tee -a $O/log
sleep 3
pkill -INT -f "status_voice_node --ros-args"; sleep 3; pkill -9 -f "status_voice_node --ros-args"
echo "$(ts) 끝, 남은 노드 $(pgrep -fc 'status_voice_node --ros-args')" | tee -a $O/log
