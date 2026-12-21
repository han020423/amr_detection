#!/usr/bin/env bash
# 개발 PC(WSL Ubuntu 24.04 + ROS Jazzy)에서 임시 HOME에 AMR-02 IPC 폴더 구조를 흉내 내고 check → install → rollback을 확인한다.
# 실제 IPC·젯슨에는 접속하지 않는다. 진짜 HOME의 파일은 바꾸지 않는다(파이썬 사용자 패키지만 읽어 씀).
#
#   bash fake_ipc_test.sh <묶음.tar.gz> <예전 객체탐지 src.tar> <예전 상태 안내 src.tar> <VLM.tar> [pkglinks|dirlink]
#   예전 src tar: git archive <커밋> ros_ws/src/... 로 만든 것(개발 PC Git Bash에서 LFS 포함)
#   pkglinks = 객체탐지 ws/src/<패키지> 가 저장소를 가리키는 링크(ros_ws/install.sh 방식), dirlink = ws/src 자체가 저장소 ros_ws/src 링크
set -uo pipefail
BUNDLE_TGZ="$(readlink -f "$1")"; OLD_VISION="$(readlink -f "$2")"; OLD_VOICE="$(readlink -f "$3")"; VLM_TAR="$(readlink -f "$4")"
FORM="${5:-pkglinks}"
REAL_HOME="$HOME"
export PYTHONUSERBASE="$REAL_HOME/.local"     # openvino 등 사용자 패키지는 진짜 HOME 것을 읽기만
export HOME="$(mktemp -d "$REAL_HOME/ipcdep_fake_${FORM}.XXXX")"
export PYTHONDONTWRITEBYTECODE=1
export AMR_ROBOT=conveyor   # 개발 PC 컴퓨터 이름은 hana-amr-02가 아니므로 IPC처럼 컨베이어형을 고르게 함
PASS=0; FAIL=0
t() { if eval "$2"; then echo "[통과] $1"; PASS=$((PASS+1)); else echo "[실패] $1"; FAIL=$((FAIL+1)); fi; }
q() { "$@" >/dev/null 2>&1; }
echo "가짜 IPC HOME: $HOME (형태 $FORM)"
set +u; source /opt/ros/jazzy/setup.bash; set -u

# ---- 가짜 IPC 만들기 ----
REPO="$HOME/Desktop/amr/amr_detection"; VWS="$HOME/Desktop/amr/amr_vision_int8_wbf_rag_ws"; SWS="$HOME/ai_status_voice_ws"
mkdir -p "$REPO" "$VWS" "$SWS/src" "$HOME/amr_remote_client" "$HOME/hana-amr-project" "$HOME/Desktop/amr/vlm" \
         "$HOME/ai_status_voice/models/quickmt_en_ko_voice_ft3_20261214" "$HOME/ai_status_voice/tts/melo_kr_ov"
tar -xf "$OLD_VISION" -C "$REPO"
( cd "$REPO" && git init -q && git add -A && git -c user.name=fake -c user.email=fake@example.invalid commit -qm "IPC 11/25 흉내" )
if [[ "$FORM" == dirlink ]]; then ln -s "$REPO/ros_ws/src" "$VWS/src"
else mkdir -p "$VWS/src"; for p in amr_vision_msgs amr_vision; do ln -s "$REPO/ros_ws/src/$p" "$VWS/src/$p"; done; fi
( cd "$VWS" && colcon build --symlink-install --packages-select amr_vision_msgs amr_vision --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3 >/dev/null 2>&1 ) || { echo "예전 객체탐지 빌드 실패"; exit 1; }
mkdir -p "$HOME/ai_status_voice_ws_tmp"; tar -xf "$OLD_VOICE" -C "$HOME/ai_status_voice_ws_tmp"
mv "$HOME/ai_status_voice_ws_tmp/ros_ws/src/"* "$SWS/src/"; rm -rf "$HOME/ai_status_voice_ws_tmp"
( cd "$SWS" && colcon build --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3 >/dev/null 2>&1 ) || { echo "예전 상태 안내 빌드 실패"; exit 1; }
tar -xf "$VLM_TAR" -C "$HOME/Desktop/amr/vlm"
printf '# BEGIN VLM IPC ENV\nsource "%s/Desktop/amr/vlm/scripts/ipc_env.bash"\n# END VLM IPC ENV\n' "$HOME" > "$HOME/.bashrc"
echo "제어 파일 흉내" > "$HOME/amr_remote_client/amr_openvino_camera_depth_amr02.py"; echo x > "$HOME/hana-amr-project/a.txt"
touch "$HOME/ai_status_voice/models/quickmt_en_ko_voice_ft3_20261214/model.bin"
ctrl_sum() { find "$HOME/amr_remote_client" "$HOME/hana-amr-project" "$HOME/Desktop/amr/vlm" "$HOME/ai_status_voice" "$HOME/.bashrc" -type f -print0 | sort -z | xargs -0 md5sum | md5sum; }
CTRL0="$(ctrl_sum)"; REPO0="$(git -C "$REPO" rev-parse HEAD)"
VWS_SRC0="$(cd "$VWS" && find src -maxdepth 1 -printf '%p→%l\n' | sort)"
# 제어 프로세스 흉내(끝까지 살아 있어야 함)
bash -c 'exec -a "python3 /x/amr_remote_client/amr_openvino_camera_depth_amr02.py" sleep 600' & CTRL_PID=$!

mkdir -p "$HOME/bundle"; tar -xzf "$BUNDLE_TGZ" -C "$HOME/bundle"
B="$(ls -d "$HOME"/bundle/amr_ai_ipc_*)"; S="$B/deploy/ipc_amr02/ipc_ai_install.sh"
C="$(sed -n 's/^commit_short=//p' "$B/BUNDLE_INFO.txt")"

echo; echo "===== 1. check (설치 전) ====="
bash "$S" check | tee "$HOME/check1.txt"
t "check: 제어 프로세스를 제어로 구분" "grep -q '\[제어\] pid $CTRL_PID' '$HOME/check1.txt'"
t "check: 상태 안내 ws 예전 버전 보임" "grep -q '상태 안내 ws' '$HOME/check1.txt'"
t "check: 저장소 깃 상태 보임" "grep -q 'amr_detection 저장소 .*master\|amr_detection 저장소 .*main' '$HOME/check1.txt'"
t "check: VLM 정지 신호 지원 보임" "grep -q '정지 신호로 시작 ○' '$HOME/check1.txt'"
t "check: 바꾼 것 없음" "[[ \"\$(ctrl_sum)\" == '$CTRL0' && -z \"\$(ls -A $HOME/ai_deploy_backup 2>/dev/null)\" ]]"

echo; echo "===== 2. install: AI 노드 실행 중이면 멈춤 ====="
bash -c 'exec -a "python3 /x/install/amr_status_voice/lib/amr_status_voice/status_voice_node" sleep 600' & AI_PID=$!
bash "$S" install > "$HOME/inst_ai.txt" 2>&1; rc=$?
tail -4 "$HOME/inst_ai.txt"
t "AI 실행 중 → 설치 거부" "[[ $rc != 0 ]] && grep -q 'AI 프로세스 실행 중' '$HOME/inst_ai.txt' && [[ ! -d $HOME/ai_deploy_backup ]]"
kill "$AI_PID" 2>/dev/null; wait "$AI_PID" 2>/dev/null

echo; echo "===== 3. install: 저장소 더러우면 멈춤 ====="
echo "# IPC에서 고침" >> "$REPO/ros_ws/src/amr_vision/config/vision.yaml"
bash "$S" install > "$HOME/inst_dirty.txt" 2>&1; rc=$?
tail -4 "$HOME/inst_dirty.txt"
t "더러운 파일 → 설치 거부, 파일 그대로" "[[ $rc != 0 ]] && grep -q '커밋 안 된 파일' '$HOME/inst_dirty.txt' && tail -1 '$REPO/ros_ws/src/amr_vision/config/vision.yaml' | grep -q 'IPC에서 고침'"
git -C "$REPO" checkout -q -- ros_ws/src/amr_vision/config/vision.yaml

echo; echo "===== 4. install ====="
bash "$S" install 2>&1 | tee "$HOME/inst.txt"; rc=${PIPESTATUS[0]}
t "install 성공" "[[ $rc == 0 ]] && grep -q '설치 끝' '$HOME/inst.txt'"
t "확인 항목 ✗ 0개" "grep -q '✗ 0개' '$HOME/inst.txt'"
t "설치 표식 커밋 $C" "grep -q 'commit_short=$C' '$SWS/src/.ai_bundle_info' && grep -q 'commit_short=$C' '$VWS/src/.ai_bundle_info'"
t "다리 노드 설치" "[[ -x $VWS/install/amr_camera_bridge/lib/amr_camera_bridge/camera_bridge ]]"
t "객체탐지 symlink 설치 유지" "[[ -L $VWS/install/amr_vision/share/amr_vision/config/vision_conveyor.yaml ]]"
t "저장소 그대로(커밋·깨끗)" "[[ \$(git -C $REPO rev-parse HEAD) == $REPO0 && -z \$(git -C $REPO status --porcelain) ]]"
t "제어·VLM·모델·bashrc 그대로" "[[ \"\$(ctrl_sum)\" == '$CTRL0' ]]"
t "백업에 예전 src 링크 보존" "ls -d $HOME/ai_deploy_backup/2*/vision/src >/dev/null"

echo; echo "===== 5. check (설치 뒤) ====="
bash "$S" check | tee "$HOME/check2.txt"
t "check: 설치 커밋·묶음과 같음" "grep -q '설치 커밋 $C' '$HOME/check2.txt' && [[ \$(grep -c '묶음과 같음' '$HOME/check2.txt') == 2 ]]"

echo; echo "===== 6. rollback ====="
bash "$S" rollback 2>&1 | tee "$HOME/rb.txt"; rc=${PIPESTATUS[0]}
t "rollback 성공" "[[ $rc == 0 ]] && grep -q '되돌리기 끝' '$HOME/rb.txt'"
t "객체탐지 src 링크 원래대로" "[[ \"\$(cd $VWS && find src -maxdepth 1 -printf '%p→%l\n' | sort)\" == \"$VWS_SRC0\" ]]"
t "상태 안내 예전 것(표식 없음)·빌드됨" "[[ ! -f $SWS/src/.ai_bundle_info && -d $SWS/install/amr_status_voice ]]"
t "다리 노드 없어짐" "[[ ! -d $VWS/install/amr_camera_bridge ]]"
t "예전 객체탐지 import" "( set +u; source $VWS/install/setup.bash; python3 -c 'import amr_vision.robot_config' )"
t "새 설치본 보존(replaced_)" "ls -d $HOME/ai_deploy_backup/2*/replaced_*/vision/src >/dev/null"
t "같은 백업으로 두 번 rollback 거부" "! bash '$S' rollback >/dev/null 2>&1"
t "저장소·제어·VLM 그대로" "[[ \$(git -C $REPO rev-parse HEAD) == $REPO0 && -z \$(git -C $REPO status --porcelain) && \"\$(ctrl_sum)\" == '$CTRL0' ]]"
t "제어 프로세스 살아 있음" "kill -0 $CTRL_PID"
kill "$CTRL_PID" 2>/dev/null
echo; echo "결과($FORM): 통과 $PASS, 실패 $FAIL — 가짜 HOME $HOME"
[[ $FAIL == 0 ]]
