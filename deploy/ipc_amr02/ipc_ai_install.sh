#!/usr/bin/env bash
# AMR-02 IPC AI 묶음 설치·확인·되돌리기. 묶음을 푼 폴더 안에서 실행한다(sudo 쓰지 않음).
#
#   bash <묶음>/deploy/ipc_amr02/ipc_ai_install.sh check              # 읽기만: 지금 설치 상태를 표로
#   bash <묶음>/deploy/ipc_amr02/ipc_ai_install.sh install            # 백업 → 상태 안내 ws·객체탐지 ws 교체·빌드 → 확인
#   bash <묶음>/deploy/ipc_amr02/ipc_ai_install.sh rollback [백업폴더] # 백업으로 되돌리고 다시 빌드(기본: 가장 최근 백업)
#
# 바꾸는 것: 상태 안내 ws(~/ai_status_voice_ws)와 객체탐지 ws(~/Desktop/amr/amr_vision_int8_wbf_rag_ws)의 src·build·install·log 뿐.
#   예전 것은 지우지 않고 ~/ai_deploy_backup/<날짜>/로 옮긴다.
# 건드리지 않는 것: 제어(~/amr_remote_client, ~/hana-amr-project 등)·제어 프로세스, VLM(~/Desktop/amr/vlm 등), 젯슨,
#   ~/Desktop/amr/amr_detection 저장소 파일(읽기만), ~/ai_status_voice(번역·TTS 모델), ~/.bashrc, 시스템 패키지.
# 경로는 환경변수로 바꿀 수 있다(개발 PC 가짜 설치 확인용): AI_VOICE_WS, AI_VISION_WS, AI_DET_REPO, AI_BACKUP_ROOT, AI_ROS_SETUP.
set -uo pipefail

MODE="${1:-}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUNDLE="$(cd "$HERE/../.." && pwd)"
VOICE_WS="${AI_VOICE_WS:-$HOME/ai_status_voice_ws}"
VISION_WS="${AI_VISION_WS:-$HOME/Desktop/amr/amr_vision_int8_wbf_rag_ws}"
DET_REPO="${AI_DET_REPO:-$HOME/Desktop/amr/amr_detection}"
BACKUP_ROOT="${AI_BACKUP_ROOT:-$HOME/ai_deploy_backup}"
ROS_SETUP="${AI_ROS_SETUP:-/opt/ros/jazzy/setup.bash}"
PY=/usr/bin/python3
VOICE_PKGS=(amr_llm_msgs amr_status_voice amr_voice_tts)
VISION_PKGS=(amr_vision_msgs amr_vision amr_camera_bridge)
VLM_CANDIDATES=("$HOME/Desktop/amr/vlm" "$HOME/hana-vlm-integration/2_vlm_IPC" "$HOME/vlm_git" "$HOME/vlm")
# 제어 프로세스(절대 건드리지 않음) / AI 프로세스(설치 전에 사용자가 끔)
CTRL_RE='amr_remote_client|hana-amr-project|amr_openvino_camera|amr02_cms_observer|amr_ws_to_ros|con02_equipment|real_amr|nav2|bt_navigator|controller_server|planner_server|amcl|map_server'
AI_RE='status_voice_node|ai_status_voice|voice_tts_node|amr_voice_tts|vision_node|amr_vision|camera_bridge|vlm_bridge|ipc_vlm|ipc_gemini_vlm|event_forwarder|ipc\.launch\.py|vlm\.launch\.py|orbbec_camera'

info() { printf '%s\n' "$*"; }
die() { printf '\n중단: %s\n' "$*" >&2; exit 1; }
ros_env() { set +u; source "$ROS_SETUP"; set -u; }
bundle_val() { sed -n "s/^$1=//p" "$BUNDLE/BUNDLE_INFO.txt" 2>/dev/null | head -1; }
row() { printf '| %s | %s | %s |\n' "$1" "$2" "$3"; }

# ---------- 공통 조사 ----------
list_procs() {  # 출력: 종류<TAB>pid<TAB>nice<TAB>명령
  local pid ni args self=$$
  while read -r pid ni args; do
    [[ "$pid" == "$self" || "$pid" == "$PPID" || "$args" == *ipc_ai_install* || "$args" == *fake_ipc_test* ]] && continue
    if [[ "$args" =~ $CTRL_RE ]]; then printf '제어\t%s\t%s\t%s\n' "$pid" "$ni" "${args:0:150}"
    elif [[ "$args" =~ $AI_RE ]]; then printf 'AI\t%s\t%s\t%s\n' "$pid" "$ni" "${args:0:150}"
    fi
  done < <(ps -eo pid=,ni=,args= 2>/dev/null)
}

src_kind() {  # ws/src 모양: 없음 / 링크→대상 / 폴더(패키지 링크 있으면 표시)
  local s="$1/src"
  if [[ -L "$s" ]]; then echo "링크→$(readlink "$s")"
  elif [[ -d "$s" ]]; then
    local links; links="$(find "$s" -maxdepth 1 -mindepth 1 -type l -printf '%f→%l ' 2>/dev/null)"
    [[ -n "$links" ]] && echo "폴더(패키지 링크: ${links% })" || echo "폴더"
  else echo "없음"; fi
}

build_mode() {  # install 안 share에 링크가 있으면 symlink 설치
  [[ -d "$1/install" ]] || { echo none; return; }
  if [[ -n "$(find "$1/install" -path '*/share/*' -type l -print -quit 2>/dev/null)" ]]; then echo symlink; else echo copy; fi
}

built_pkgs() {  # install에 실제로 빌드된 패키지
  local d p out=()
  [[ -d "$1/install" ]] || return 0
  for d in "$1"/install/*/; do p="$(basename "$d")"; [[ -d "$d/share/$p" ]] && out+=("$p"); done
  echo "${out[*]:-}"
}

marker() {  # 이 스크립트로 설치했으면 커밋 번호
  local f="$1/src/.ai_bundle_info"
  [[ -f "$f" ]] && sed -n 's/^commit_short=//p' "$f" | head -1
}

compare_src() {  # 묶음 패키지와 ws/src 비교 → "같음" 또는 "다른 파일 N(…)"
  "$PY" - "$BUNDLE/ros_ws/src" "$1/src" "$2" <<'PYEOF'
import hashlib, os, sys
bsrc, wsrc, pkgs = sys.argv[1], sys.argv[2], sys.argv[3].split()
def walk(root):
    out = {}
    for d, dirs, fs in os.walk(root, followlinks=True):
        dirs[:] = [x for x in dirs if x not in ('__pycache__', '.pytest_cache')]
        for f in fs:
            if not f.endswith('.pyc'):
                p = os.path.join(d, f); out[os.path.relpath(p, root)] = p
    return out
def h(p):
    try:
        with open(p, 'rb') as f: return hashlib.sha256(f.read()).hexdigest()
    except OSError: return None
parts = []
for pkg in pkgs:
    b, w = os.path.join(bsrc, pkg), os.path.join(wsrc, pkg)
    if not os.path.isdir(w):
        parts.append(f'{pkg} 없음'); continue
    bf, wf = walk(b), walk(w)
    changed = sum(1 for k in bf if k in wf and h(bf[k]) != h(wf[k]))
    missing = sum(1 for k in bf if k not in wf)
    extra = sum(1 for k in wf if k not in bf)
    if changed or missing or extra:
        parts.append(f'{pkg} 바뀜{changed}·새파일{missing}·IPC에만{extra}')
print('묶음과 같음' if not parts else ', '.join(parts))
PYEOF
}

pkg_versions() {
  local p out=()
  for p in "$@"; do
    local x="$WS_FOR_VER/src/$p/package.xml"
    [[ -f "$x" ]] && out+=("$p $(sed -n 's:.*<version>\(.*\)</version>.*:\1:p' "$x" | head -1)")
  done
  local IFS=,; echo "${out[*]:-없음}"
}

repo_state() {  # DET_REPO 깃 상태 → 전역 REPO_* 채움
  REPO_GIT=0; REPO_DESC="없음"; REPO_DIRTY_WS=""; REPO_DIRTY_OTHER=""
  [[ -e "$DET_REPO" ]] || return 0
  if ! GIT_OPTIONAL_LOCKS=0 git -C "$DET_REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then REPO_DESC="깃 아님"; return 0; fi
  REPO_GIT=1
  local br c st
  br="$(git -C "$DET_REPO" branch --show-current 2>/dev/null)"; c="$(git -C "$DET_REPO" log -1 --format='%h %cs' 2>/dev/null)"
  st="$(GIT_OPTIONAL_LOCKS=0 git -C "$DET_REPO" status --porcelain --untracked-files=normal 2>/dev/null)"
  REPO_DIRTY_WS="$(printf '%s\n' "$st" | awk 'NF && $NF ~ /^ros_ws\//')"
  REPO_DIRTY_OTHER="$(printf '%s\n' "$st" | awk 'NF && $NF !~ /^ros_ws\//')"
  REPO_DESC="${br:-분리됨} ${c}"
}

vlm_report() {  # VLM 설치본별 기능 확인(읽기만)
  local d any=0 used=""
  used="$(sed -n '/BEGIN VLM IPC ENV/,/END VLM IPC ENV/p' "$HOME/.bashrc" 2>/dev/null | grep -o '[^ "]*ipc_env.bash' | head -1)"
  used="${used/#\~/$HOME}"; used="${used//\$HOME/$HOME}"; used="${used//\$\{HOME\}/$HOME}"
  for d in "${VLM_CANDIDATES[@]}"; do
    [[ -d "$d" ]] || continue
    any=1
    local ver feats=() lf="$d/launch/vlm.launch.py" ip="$d/scripts/ipc_vlm.py"
    if git -C "$d" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
      ver="깃 $(git -C "$d" log -1 --format='%h %cs' 2>/dev/null)"
    else ver="깃 아님"; fi
    [[ -f "$d/launch/ipc.launch.py" ]] && feats+=("ipc.launch ○") || feats+=("ipc.launch ✗")
    grep -q "'camera_source': 'ros'" "$d/launch/ipc.launch.py" 2>/dev/null && feats+=("camera ros 기본 ○")
    if grep -q block_trigger "$lf" 2>/dev/null && grep -q StopBlockEvents "$d/src/blocking.py" 2>/dev/null; then feats+=("정지 신호로 시작 ○")
    else feats+=("정지 신호로 시작 ✗(6bfa39b 이전)"); fi
    grep -q "VLM_RMW" "$lf" 2>/dev/null && feats+=("통신: launch가 Fast DDS xml 생성·rmw 선택") \
      || { grep -q fastdds_launch_ "$lf" 2>/dev/null && feats+=("통신: launch가 Fast DDS xml 생성(rmw 선택 없음)"); }
    grep -q dds_whitelist "$lf" 2>/dev/null && feats+=("dds_whitelist ○")
    grep -q acs_token_file "$lf" 2>/dev/null && feats+=("acs_token ○")
    grep -q acs_serial_number "$lf" 2>/dev/null && feats+=("기체번호 인자 ○")
    [[ -f "$d/tools/acs_mock/server.py" ]] && feats+=("가짜 ACS 도구 ○")
    grep -q llm_enable "$lf" 2>/dev/null && feats+=("llm_enable(12/09) ○")
    grep -q "stop_qos" "$ip" 2>/dev/null && grep -q "TRANSIENT_LOCAL" <(grep stop_qos "$ip") && feats+=("정지 구독 TRANSIENT_LOCAL")
    local pr; pr="$(cat "$d/ros2_install/vlm_bridge/share/vlm_bridge/project_root.txt" 2>/dev/null)"
    local mark=""; [[ -n "$used" && "$used" == "$d"* ]] && mark=" [~/.bashrc가 씀]"
    row "VLM ${d/#$HOME/\~}" "$ver${pr:+, 빌드 위치 ${pr/#$HOME/\~}}$mark" "$(IFS=,; echo "${feats[*]}")"
  done
  [[ $any == 1 ]] || row "VLM" "후보 폴더 없음" "${VLM_CANDIDATES[*]/#$HOME/\~}"
  [[ -n "$used" ]] && row "VLM ~/.bashrc" "${used/#$HOME/\~}" "이 설치본의 ros2_install을 씀" || row "VLM ~/.bashrc" "VLM 블록 없음" "-"
}

vision_python() {  # 객체탐지 실행 파이썬(vision_node 첫 줄)
  local f="$VISION_WS/install/amr_vision/lib/amr_vision/vision_node" line
  if [[ -f "$f" ]]; then line="$(head -1 "$f")"; line="${line#\#!}"; line="${line%% *}"; [[ -x "$line" ]] && { echo "$line"; return; }; fi
  echo "$PY"
}

ko_fonts() { fc-list :lang=ko family 2>/dev/null | sort -u | head -3 | paste -sd'/' -; }

# ---------- check ----------
do_check() {
  local bc; bc="$(bundle_val commit_short)"
  info "AMR-02 AI 설치 확인(읽기만) — $(date '+%F %T') $(hostname), 묶음 커밋 ${bc:-?}"
  info "| 항목 | 지금 IPC | 판단 |"
  info "|---|---|---|"
  local ws key pk
  for key in voice vision; do
    if [[ $key == voice ]]; then ws="$VOICE_WS"; pk="${VOICE_PKGS[*]}"; else ws="$VISION_WS"; pk="${VISION_PKGS[*]}"; fi
    local label; [[ $key == voice ]] && label="상태 안내 ws" || label="객체탐지 ws"
    if [[ ! -d "$ws" ]]; then row "$label" "없음(${ws/#$HOME/\~})" "install이 새로 만듦"; continue; fi
    local m; m="$(marker "$ws")"
    WS_FOR_VER="$ws"
    row "$label" "${ws/#$HOME/\~}, src $(src_kind "$ws")" "설치 커밋 ${m:-표시 없음(이 스크립트 전 설치)}, 빌드 $(build_mode "$ws"): $(built_pkgs "$ws")"
    row "  └ 패키지 버전" "$(pkg_versions $pk)" "$( [[ -d "$ws/src" ]] && compare_src "$ws" "$pk" || echo 'src 없음')"
  done
  repo_state
  local dw=0 do=0
  [[ -n "$REPO_DIRTY_WS" ]] && dw=$(printf '%s\n' "$REPO_DIRTY_WS" | wc -l)
  [[ -n "$REPO_DIRTY_OTHER" ]] && do=$(printf '%s\n' "$REPO_DIRTY_OTHER" | wc -l)
  if [[ $REPO_GIT == 1 ]]; then
    row "amr_detection 저장소" "$REPO_DESC" "더러운 파일 ros_ws 안 ${dw}개$( ((dw)) && echo '(install 멈춤)'), 밖 ${do}개(참고)"
  else row "amr_detection 저장소" "$REPO_DESC (${DET_REPO/#$HOME/\~})" "-"; fi
  vlm_report
  local f; f="$(ko_fonts)"
  row "한글 글꼴" "${f:-없음}" "$( [[ -n "$f" ]] && echo ○ || echo '없음 → 사용자가: sudo apt install fonts-nanum (없으면 화면 이름이 영어)')"
  local vp pil; vp="$(vision_python)"; pil="$("$vp" -c 'import PIL; print(PIL.__version__)' 2>/dev/null)"
  row "Pillow" "${pil:-없음} ($vp)" "$( [[ -n "$pil" ]] && echo ○ || echo '없음 → 사용자가: sudo apt install python3-pil')"
  local cy="$VISION_WS/install/amr_vision/share/amr_vision/config/vision_conveyor.yaml"
  local robot="리프트형(이름 모름)"; case "${AMR_ROBOT:-}" in conveyor) robot="컨베이어형(AMR_ROBOT)";; lift) robot="리프트형(AMR_ROBOT)";; *) [[ "$(hostname)" == hana-amr-02 ]] && robot="컨베이어형(이름)";; esac
  row "컨베이어형 설정" "$( [[ -f "$cy" ]] && echo '설치됨' || echo '지금 설치본에 없음')" "자동 선택: $robot$( [[ -f "$BUNDLE/ros_ws/src/amr_vision/config/vision_conveyor.yaml" ]] && echo ', 묶음에 있음')"
  local tm="$HOME/ai_status_voice/models/quickmt_en_ko_voice_ft3_20261214/model.bin" tts="$HOME/ai_status_voice/tts/melo_kr_ov" pl="$HOME/hana-vlm-integration/2_vlm_IPC/.pylib/translate"
  row "번역·음성 자료" "번역 모델 $( [[ -f $tm ]] && echo ○ || echo ✗), TTS 모델 $( [[ -d $tts ]] && echo ○ || echo ✗), 번역 pylib $( [[ -d $pl ]] && echo ○ || echo ✗)" "install이 바꾸지 않음"
  local procs nc na; procs="$(list_procs)"
  nc=$(printf '%s\n' "$procs" | grep -c '^제어' || true); na=$(printf '%s\n' "$procs" | grep -c '^AI' || true)
  row "실행 중 프로세스" "제어 ${nc}개, AI ${na}개" "$( ((na)) && echo 'install 전에 AI만 끄기(아래 목록)' || echo 'AI 꺼짐 → install 가능')"
  if [[ -n "$procs" ]]; then
    info ""; info "실행 중(제어는 건드리지 않음):"
    printf '%s\n' "$procs" | awk -F'\t' '{printf "  [%s] pid %s nice %s  %s\n", $1, $2, $3, $4}'
  fi
  if ((dw)); then info ""; info "amr_detection ros_ws 안 커밋 안 된 파일:"; printf '%s\n' "$REPO_DIRTY_WS" | sed 's/^/  /'; fi
}

# ---------- install ----------
verify_bundle() {
  [[ -f "$BUNDLE/BUNDLE_INFO.txt" && -f "$BUNDLE/MANIFEST.sha256" ]] || die "묶음 파일(BUNDLE_INFO.txt·MANIFEST.sha256)이 없습니다. 묶음을 푼 폴더 안의 스크립트를 실행하세요."
  (cd "$BUNDLE" && sha256sum --quiet -c MANIFEST.sha256) || die "묶음 파일이 손상됐습니다(sha256 불일치). 다시 옮기세요."
  local p; for p in "${VOICE_PKGS[@]}" "${VISION_PKGS[@]}"; do [[ -f "$BUNDLE/ros_ws/src/$p/package.xml" ]] || die "묶음에 $p가 없습니다."; done
  [[ -f "$ROS_SETUP" ]] || die "ROS 설정 파일이 없습니다: $ROS_SETUP"
}

stop_if_ai_running() {
  local procs ai; procs="$(list_procs)"; ai="$(printf '%s\n' "$procs" | grep '^AI' || true)"
  if [[ -n "$ai" ]]; then
    info "실행 중인 AI 프로세스가 있습니다. 각 터미널에서 Ctrl+C로 끈 뒤 다시 실행하세요(제어 프로세스는 끄지 마세요):"
    printf '%s\n' "$ai" | awk -F'\t' '{printf "  pid %s  %s\n", $2, $4}'
    die "AI 프로세스 실행 중"
  fi
  local nc; nc=$(printf '%s\n' "$procs" | grep -c '^제어' || true)
  info "제어 프로세스 ${nc}개 실행 중 — 건드리지 않음. 빌드는 nice -n 19로 낮춰 돌림."
}

colcon_cmd() { if "$PY" -c 'import colcon_core' 2>/dev/null; then echo "$PY -m colcon"; else echo colcon; fi; }

build_ws() {  # build_ws <ws> <mode> <로그> <패키지...>
  local ws="$1" mode="$2" log="$3"; shift 3
  local sym=(); [[ "$mode" == symlink ]] && sym=(--symlink-install)
  info "빌드: ${ws/#$HOME/\~} ($mode) $*"
  ( cd "$ws" && ros_env && nice -n 19 $(colcon_cmd) build "${sym[@]}" --packages-select "$@" \
      --cmake-args "-DPython3_EXECUTABLE=$PY" ) >"$log" 2>&1
  local rc=$?
  tail -3 "$log" | sed 's/^/  /'
  return $rc
}

backup_ws() {  # backup_ws <key> <ws> <dir>
  local key="$1" ws="$2" d="$3/$1" x
  mkdir -p "$d"
  { echo "path=$ws"; echo "existed=$([[ -d "$ws" ]] && echo 1 || echo 0)"
    echo "src_kind=$(src_kind "$ws")"; echo "mode=$(build_mode "$ws")"; echo "pkgs=$(built_pkgs "$ws")"
    echo "marker=$(marker "$ws")"; } > "$d/META"
  for x in src build install log; do
    if [[ -e "$ws/$x" || -L "$ws/$x" ]]; then mv "$ws/$x" "$d/$x" || die "백업 옮기기 실패: $ws/$x"; fi
  done
}

meta() { sed -n "s/^$2=//p" "$1/META" | head -1; }

new_mode() {  # 예전과 같은 빌드 방식(없으면 상태 안내 copy, 객체탐지 symlink)
  local m; m="$(meta "$1" mode)"
  [[ "$m" == none || -z "$m" ]] && m="$2"
  echo "$m"
}

place_src() {  # place_src <ws> <패키지...>
  local ws="$1" p; shift
  mkdir -p "$ws/src"
  for p in "$@"; do cp -a "$BUNDLE/ros_ws/src/$p" "$ws/src/" || die "복사 실패: $p"; done
  cp "$BUNDLE/BUNDLE_INFO.txt" "$ws/src/.ai_bundle_info"
}

V_OK=0; V_NG=0
ok() { info "  ○ $*"; V_OK=$((V_OK+1)); }
ng() { info "  ✗ $*"; V_NG=$((V_NG+1)); }

verify_install() {
  info ""; info "설치 뒤 확인"
  local vshare="$VOICE_WS/install/amr_status_voice/share/amr_status_voice" ishare="$VISION_WS/install/amr_vision/share/amr_vision"
  local out
  out="$("$PY" - "$vshare/config/status_voice_amr02.yaml" <<'PYEOF'
import sys, yaml
p = yaml.safe_load(open(sys.argv[1], encoding='utf-8'))['amr_status_voice']['ros__parameters']
items = set()
def walk(v):
    if isinstance(v, dict): [walk(x) for x in v.values()]
    elif isinstance(v, list): [walk(x) for x in v]
    elif isinstance(v, str): items.add(v.strip())
walk(p)
for k in ('voice.ko_split', 'voice.start_after_turn', 'voice.skip_if_stop_signal', 'map_profile'):
    print(('OK ' if f'{k}=true' in items else 'NG ') + f'{k}=true')
print(('OK ' if p.get('lift_present') is False else 'NG ') + f"lift_present={p.get('lift_present')}")
PYEOF
)" || out="NG status_voice_amr02.yaml 읽기 실패"
  while read -r tag rest; do [[ $tag == OK ]] && ok "상태 안내 설정 $rest" || ng "상태 안내 설정 $rest"; done <<<"$out"
  out="$("$PY" - "$ishare/config/vision_conveyor.yaml" "$ishare/config/vision.yaml" <<'PYEOF'
import sys, yaml
for f in sys.argv[1:]:
    p = yaml.safe_load(open(f, encoding='utf-8'))['amr_vision']['ros__parameters']
    name = f.rsplit('/', 1)[-1]
    print(('OK ' if p.get('display_style') == 'names_ko' else 'NG ') + f"{name} display_style={p.get('display_style')}, image_rotation_deg={p.get('image_rotation_deg')}, camera_height_m={p.get('camera_height_m')}")
PYEOF
)" || out="NG vision 설정 읽기 실패"
  while read -r tag rest; do [[ $tag == OK ]] && ok "객체탐지 $rest" || ng "객체탐지 $rest"; done <<<"$out"
  grep -q display_style "$ishare/launch/vision.launch.py" 2>/dev/null && ok "vision.launch.py display_style 인자" || ng "vision.launch.py display_style 인자 없음"
  local exe="$VISION_WS/install/amr_camera_bridge/lib/amr_camera_bridge/camera_bridge"
  [[ -x "$exe" ]] && ok "다리 노드 실행 파일 ${exe/#$HOME/\~}" || ng "다리 노드 실행 파일 없음"
  [[ -f "$VISION_WS/install/amr_camera_bridge/share/amr_camera_bridge/launch/camera_bridge.launch.py" ]] && ok "camera_bridge.launch.py" || ng "camera_bridge.launch.py 없음"
  local vp; vp="$(vision_python)"
  out="$( ros_env; set +u; source "$VISION_WS/install/setup.bash"; set -u
    "$vp" -c 'import amr_vision.display, amr_vision.robot_config, amr_vision.node, amr_camera_bridge.node, amr_vision_msgs.msg; print("OK")' 2>&1 | tail -1
    ros2 pkg executables amr_camera_bridge 2>&1 | tr '\n' ' ' )"
  [[ "$out" == OK* ]] && ok "객체탐지·다리 노드 import ($vp), $(echo "$out" | sed -n '1!p' | head -1)" || ng "객체탐지 import: $out"
  out="$( ros_env; set +u; source "$VOICE_WS/install/setup.bash"; set -u
    "$PY" -c 'import amr_status_voice.core, amr_status_voice.ko, amr_status_voice.node, amr_voice_tts.node, amr_llm_msgs.action; print("OK")' 2>&1 | tail -1 )"
  [[ "$out" == OK ]] && ok "상태 안내·음성 import" || ng "상태 안내 import: $out"
  out="$( ros_env; set +u; source "$VISION_WS/install/setup.bash"; set -u
    "$vp" -c 'from amr_vision.display import find_font; print(find_font() or "")' 2>/dev/null )"
  [[ -n "$out" ]] && ok "한글 글꼴 $out" || ng "한글 글꼴 없음 → 사용자가: sudo apt install fonts-nanum (그 전에는 화면 이름이 영어)"
  "$vp" -c 'import PIL' 2>/dev/null && ok "Pillow ($vp)" || ng "Pillow 없음 → 사용자가: sudo apt install python3-pil"
  local robot; robot="$( ros_env; set +u; source "$VISION_WS/install/setup.bash"; set -u
    "$vp" -c 'from amr_vision.robot_config import select; r=select(); print(r[1], "(", r[2], ")")' 2>/dev/null )"
  [[ "$robot" == vision_conveyor.yaml* ]] && ok "자동 설정 선택: $robot" || ng "자동 설정 선택: ${robot:-?} → 실행 때 params_file:=…/vision_conveyor.yaml 또는 AMR_ROBOT=conveyor"
}

do_install() {
  verify_bundle
  local bc; bc="$(bundle_val commit_short)"
  info "묶음 $(bundle_val bundle) (커밋 $bc) 설치 시작 — $(date '+%F %T')"
  stop_if_ai_running
  repo_state
  if [[ $REPO_GIT == 1 && -n "$REPO_DIRTY_WS" && "${AI_ALLOW_DIRTY:-0}" != 1 ]]; then
    info "~/Desktop/amr/amr_detection의 ros_ws 안에 커밋 안 된 파일이 있습니다(IPC에서 직접 고친 것일 수 있음):"
    printf '%s\n' "$REPO_DIRTY_WS" | sed 's/^/  /'
    info "새 설치는 이 저장소를 바꾸지 않지만, 객체탐지가 이 변경 대신 묶음 파일을 쓰게 됩니다."
    info "내용을 확인한 뒤(git -C $DET_REPO diff) 그래도 진행하려면: AI_ALLOW_DIRTY=1 bash $0 install"
    die "amr_detection 저장소에 커밋 안 된 파일"
  fi
  [[ $REPO_GIT == 1 && -n "$REPO_DIRTY_OTHER" ]] && info "참고: amr_detection ros_ws 밖 커밋 안 된 파일 $(printf '%s\n' "$REPO_DIRTY_OTHER" | wc -l)개(건드리지 않음)"
  local bk="$BACKUP_ROOT/$(date +%Y%m%d_%H%M%S)"
  mkdir -p "$bk" || die "백업 폴더를 만들 수 없습니다: $bk"
  cp "$BUNDLE/BUNDLE_INFO.txt" "$bk/INSTALLED_BUNDLE.txt"
  info "백업: ${bk/#$HOME/\~} (예전 src·build·install·log를 옮김, 지우지 않음)"
  backup_ws voice "$VOICE_WS" "$bk"
  backup_ws vision "$VISION_WS" "$bk"
  local vmode imode
  vmode="$(new_mode "$bk/voice" copy)"; imode="$(new_mode "$bk/vision" symlink)"
  place_src "$VOICE_WS" "${VOICE_PKGS[@]}"
  place_src "$VISION_WS" "${VISION_PKGS[@]}"
  local fail=0
  build_ws "$VOICE_WS" "$vmode" "$bk/build_voice.log" "${VOICE_PKGS[@]}" || fail=1
  build_ws "$VISION_WS" "$imode" "$bk/build_vision.log" "${VISION_PKGS[@]}" || fail=1
  if ((fail)); then
    info "빌드 실패. 로그: ${bk/#$HOME/\~}/build_*.log"
    die "되돌리려면: bash $0 rollback ${bk}"
  fi
  verify_install
  info ""
  info "설치 끝: 확인 ○ ${V_OK}개, ✗ ${V_NG}개. 백업 ${bk/#$HOME/\~}"
  info "되돌리기: bash $0 rollback ${bk}"
  ((V_NG)) && info "✗ 항목(글꼴·Pillow 등)은 위 안내대로 처리하세요. 노드 실행은 deploy/ipc_amr02/로봇_테스트_순서.md 순서대로."
  return 0
}

# ---------- rollback ----------
do_rollback() {
  local bk="${1:-}"
  if [[ -z "$bk" ]]; then bk="$(ls -1d "$BACKUP_ROOT"/2*/ 2>/dev/null | sort | tail -1)"; bk="${bk%/}"; fi
  [[ -n "$bk" && -f "$bk/voice/META" && -f "$bk/vision/META" ]] || die "백업 폴더가 없거나 비었습니다: ${bk:-$BACKUP_ROOT}"
  [[ -f "$bk/RESTORED_AT" ]] && die "이미 되돌린 백업입니다($(cat "$bk/RESTORED_AT")). 다른 백업을 고르세요."
  [[ -f "$ROS_SETUP" ]] || die "ROS 설정 파일이 없습니다: $ROS_SETUP"
  info "되돌리기: ${bk/#$HOME/\~} — $(date '+%F %T')"
  stop_if_ai_running
  local now; now="$(date +%Y%m%d_%H%M%S)"
  local key fail=0
  for key in voice vision; do
    local d="$bk/$key" ws mode pkgs x
    ws="$(meta "$d" path)"; mode="$(meta "$d" mode)"; pkgs="$(meta "$d" pkgs)"
    [[ -n "$ws" ]] || die "META에 경로 없음: $d"
    # 지금 것(새 설치)은 지우지 않고 백업 폴더 안 replaced_<시각>/로 옮긴다
    mkdir -p "$bk/replaced_$now/$key"
    for x in src build install log; do
      [[ -e "$ws/$x" || -L "$ws/$x" ]] && { mv "$ws/$x" "$bk/replaced_$now/$key/$x" || die "옮기기 실패: $ws/$x"; }
    done
    for x in src build install log; do
      [[ -e "$d/$x" || -L "$d/$x" ]] && { mkdir -p "$ws"; mv "$d/$x" "$ws/$x" || die "되돌리기 실패: $x"; }
    done
    info "$key: 예전 것으로 되돌림 (${ws/#$HOME/\~}, src $(meta "$d" src_kind))"
    if [[ -n "$pkgs" && "$mode" != none ]]; then
      build_ws "$ws" "$mode" "$bk/rebuild_${key}_$now.log" $pkgs || { fail=1; info "  다시 빌드 실패: ${bk/#$HOME/\~}/rebuild_${key}_$now.log"; }
    else
      info "  예전에 빌드된 것이 없어 빌드 건너뜀"
    fi
  done
  echo "$now" > "$bk/RESTORED_AT"
  info ""
  ((fail)) && die "되돌렸지만 다시 빌드가 실패했습니다. 위 로그를 보세요(예전 install은 그대로 둠)."
  info "되돌리기 끝. 새 설치본은 ${bk/#$HOME/\~}/replaced_$now/에 있습니다."
}

case "$MODE" in
  check) do_check ;;
  install) do_install ;;
  rollback) do_rollback "${2:-}" ;;
  *) echo "사용법: bash $0 check | install | rollback [백업폴더]" >&2; exit 2 ;;
esac
