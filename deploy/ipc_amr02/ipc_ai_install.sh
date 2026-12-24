#!/usr/bin/env bash
# AMR-02 IPC AI 묶음 설치·확인·되돌리기. 묶음을 푼 폴더 안에서 실행한다(sudo 쓰지 않음).
#
#   bash <묶음>/deploy/ipc_amr02/ipc_ai_install.sh check              # 읽기만: 지금 설치 상태를 표로
#   bash <묶음>/deploy/ipc_amr02/ipc_ai_install.sh install            # 백업 → 상태 안내 ws 교체·객체탐지 저장소 checkout → 빌드 → 확인
#   bash <묶음>/deploy/ipc_amr02/ipc_ai_install.sh rollback [백업폴더] # 백업으로 되돌리고 다시 빌드(기본: 가장 최근 백업)
#
# 상태 안내 ws(~/ai_status_voice_ws): 묶음 패키지를 ws/src에 복사(예전 src·build·install·log는 백업 폴더로 옮김).
# 객체탐지(10/30 결정 "실행 폴더는 깃으로 통일"): ws/src가 가리키는 ~/Desktop/amr/amr_detection에서
#   묶음 커밋을 git fetch(origin, 안 되면 묶음 안 amr_detection.bundle) → git checkout -B <묶음 브랜치> <묶음 커밋>
#   → ws에서 colcon build --symlink-install. ws/src 링크 구조는 그대로(패키지별 링크면 없는 패키지 링크만 더함: amr_camera_bridge·amr_ai_bringup).
#   예전 브랜치·커밋은 백업 폴더 META에 적고, ws의 build·install·log는 백업 폴더로 옮긴다.
# 건드리지 않는 것: 제어(~/amr_remote_client, ~/hana-amr-project 등)·제어 프로세스, VLM(~/Desktop/amr/vlm 등), 젯슨,
#   ~/ai_status_voice(번역·TTS 모델), ~/.bashrc, 시스템 패키지. 저장소에 커밋 안 된 변경이 있으면 멈춤.
# 경로는 환경변수로 바꿀 수 있다(개발 PC 가짜 설치 확인용): AI_VOICE_WS, AI_VISION_WS, AI_DET_REPO, AI_BACKUP_ROOT, AI_ROS_SETUP.
# 받는 곳: AI_GIT_SOURCE=auto(기본: origin → 안 되면 묶음) / origin / bundle
set -uo pipefail

MODE="${1:-}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUNDLE="$(cd "$HERE/../.." && pwd)"
VOICE_WS="${AI_VOICE_WS:-$HOME/ai_status_voice_ws}"
VISION_WS="${AI_VISION_WS:-$HOME/Desktop/amr/amr_vision_int8_wbf_rag_ws}"
DET_REPO="${AI_DET_REPO:-$HOME/Desktop/amr/amr_detection}"
BACKUP_ROOT="${AI_BACKUP_ROOT:-$HOME/ai_deploy_backup}"
ROS_SETUP="${AI_ROS_SETUP:-/opt/ros/jazzy/setup.bash}"
GIT_SOURCE="${AI_GIT_SOURCE:-auto}"
GIT_BUNDLE="$BUNDLE/amr_detection.bundle"
PY=/usr/bin/python3
VOICE_PKGS=(amr_llm_msgs amr_status_voice amr_voice_tts)
VISION_PKGS=(amr_vision_msgs amr_vision amr_camera_bridge amr_ai_bringup)
MODEL_DIR_REL=ros_ws/src/amr_vision/models
VLM_CANDIDATES=("$HOME/Desktop/amr/vlm" "$HOME/hana-vlm-integration/2_vlm_IPC" "$HOME/vlm_git" "$HOME/vlm")
# 제어 프로세스(절대 건드리지 않음) / AI 프로세스(설치 전에 사용자가 끔)
CTRL_RE='amr_remote_client|hana-amr-project|amr_openvino_camera|amr02_cms_observer|amr_ws_to_ros|con02_equipment|real_amr|nav2|bt_navigator|controller_server|planner_server|amcl|map_server'
AI_RE='status_voice_node|ai_status_voice|voice_tts_node|amr_voice_tts|vision_node|amr_vision|camera_bridge|vlm_bridge|ipc_vlm|ipc_gemini_vlm|event_forwarder|ipc\.launch\.py|vlm\.launch\.py|orbbec_camera'
# 원격 접속은 묻지 않고(비밀번호 창 없이) 짧게
export GIT_TERMINAL_PROMPT=0
export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -o BatchMode=yes -o ConnectTimeout=10}"

info() { printf '%s\n' "$*"; }
die() { printf '\n중단: %s\n' "$*" >&2; exit 1; }
ros_env() { set +u; source "$ROS_SETUP"; set -u; }
bundle_val() { sed -n "s/^$1=//p" "$BUNDLE/BUNDLE_INFO.txt" 2>/dev/null | head -1; }
row() { printf '| %s | %s | %s |\n' "$1" "$2" "$3"; }
tl() { local s="$1"; [[ "$s" == "$HOME"* ]] && s="~${s#"$HOME"}"; printf '%s' "$s"; }
g() { git -C "$DET_REPO" "$@"; }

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
  if [[ -L "$s" ]]; then echo "링크→$(tl "$(readlink "$s")")"
  elif [[ -d "$s" ]]; then
    local links; links="$(find "$s" -maxdepth 1 -mindepth 1 -type l -printf '%f ' 2>/dev/null)"
    [[ -n "$links" ]] && echo "폴더(패키지 링크: ${links% })" || echo "폴더"
  else echo "없음"; fi
}

vision_layout() {  # 객체탐지 ws/src가 저장소를 어떻게 가리키나: dirlink / pkglinks / 그 밖(이유)
  local s="$VISION_WS/src" repo_src; repo_src="$(readlink -f "$DET_REPO/ros_ws/src" 2>/dev/null)"
  if [[ -L "$s" ]]; then
    [[ "$(readlink -f "$s")" == "$repo_src" ]] && echo dirlink || echo "other:src 링크가 다른 곳($(readlink -f "$s"))"
  elif [[ -L "$s/amr_vision" ]]; then
    [[ "$(readlink -f "$s/amr_vision")" == "$repo_src/amr_vision" ]] && echo pkglinks || echo "other:amr_vision 링크가 다른 곳($(readlink -f "$s/amr_vision"))"
  elif [[ -d "$s" ]]; then echo "other:src가 저장소 링크가 아닌 복사본"
  else echo "other:src 없음"; fi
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

marker() {  # 이 스크립트로 설치했으면 커밋 번호(상태 안내: ws/src/.ai_bundle_info, 객체탐지: ws/.ai_bundle_info)
  [[ -f "$1" ]] && sed -n 's/^commit_short=//p' "$1" | head -1
}

compare_src() {  # 묶음 패키지와 ws/src 비교 → "묶음과 같음" 또는 패키지별 차이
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

pkg_versions() {  # pkg_versions <ws> <패키지...>
  local ws="$1" p out=(); shift
  for p in "$@"; do
    local x="$ws/src/$p/package.xml"
    [[ -f "$x" ]] && out+=("$p $(sed -n 's:.*<version>\(.*\)</version>.*:\1:p' "$x" | head -1)")
  done
  local IFS=,; echo "${out[*]:-없음}"
}

repo_state() {  # DET_REPO 깃 상태 → 전역 REPO_* 채움
  REPO_GIT=0; REPO_DESC="없음"; REPO_BRANCH=""; REPO_COMMIT=""; REPO_DIRTY_STOP=""; REPO_DIRTY_INFO=""
  [[ -e "$DET_REPO" ]] || return 0
  if ! GIT_OPTIONAL_LOCKS=0 g rev-parse --is-inside-work-tree >/dev/null 2>&1; then REPO_DESC="깃 아님"; return 0; fi
  REPO_GIT=1
  local st
  REPO_BRANCH="$(g branch --show-current 2>/dev/null)"; REPO_COMMIT="$(g rev-parse HEAD 2>/dev/null)"
  st="$(GIT_OPTIONAL_LOCKS=0 g status --porcelain --untracked-files=normal 2>/dev/null)"
  # 멈추는 것: 추적 파일 변경(어디든) + ros_ws 안 새 파일. 참고만: ros_ws 밖 새 파일(예: 등록 사진)
  REPO_DIRTY_STOP="$(printf '%s\n' "$st" | awk 'NF && ($1 != "??" || $NF ~ /^ros_ws\//)')"
  REPO_DIRTY_INFO="$(printf '%s\n' "$st" | awk 'NF && $1 == "??" && $NF !~ /^ros_ws\//')"
  REPO_DESC="${REPO_BRANCH:-(브랜치 아님)} $(g log -1 --format='%h %cs' 2>/dev/null)"
}

lines() { [[ -z "$1" ]] && echo 0 || printf '%s\n' "$1" | wc -l; }

pointer_models() {  # 저장소 모델 .bin 가운데 LFS 포인터로 남은 것
  local f
  for f in "$DET_REPO/$MODEL_DIR_REL"/*/*.bin; do
    [[ -f "$f" ]] || continue
    head -c 40 "$f" | grep -q '^version https://git-lfs' && echo "$f"
  done
}

model_sizes() {
  local f out=()
  for f in "$DET_REPO/$MODEL_DIR_REL"/*/*.bin; do [[ -f "$f" ]] && out+=("$(basename "$f") $(( $(stat -c %s "$f") / 1024 ))KB"); done
  local IFS=,; echo "${out[*]:-모델 파일 없음}"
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
    row "VLM $(tl "$d")" "$ver${pr:+, 빌드 위치 $(tl "$pr")}$mark" "$(IFS=,; echo "${feats[*]}")"
  done
  [[ $any == 1 ]] || row "VLM" "후보 폴더 없음" "$(for d in "${VLM_CANDIDATES[@]}"; do tl "$d"; echo -n ' '; done)"
  [[ -n "$used" ]] && row "VLM ~/.bashrc" "$(tl "$used")" "이 설치본의 ros2_install을 씀" || row "VLM ~/.bashrc" "VLM 블록 없음" "-"
}

vision_python() {  # 객체탐지 실행 파이썬(vision_node 첫 줄)
  local f="$VISION_WS/install/amr_vision/lib/amr_vision/vision_node" line
  if [[ -f "$f" ]]; then line="$(head -1 "$f")"; line="${line#\#!}"; line="${line%% *}"; [[ -x "$line" ]] && { echo "$line"; return; }; fi
  echo "$PY"
}

ko_fonts() { fc-list :lang=ko family 2>/dev/null | sort -u | head -3 | paste -sd'/' -; }

# ---------- check ----------
do_check() {
  local bc br; bc="$(bundle_val commit_short)"; br="$(bundle_val branch)"
  info "AMR-02 AI 설치 확인(읽기만) — $(date '+%F %T') $(hostname), 묶음 ${br:-?} 커밋 ${bc:-?}"
  info "| 항목 | 지금 IPC | 판단 |"
  info "|---|---|---|"
  # 상태 안내 ws(복사 방식)
  if [[ -d "$VOICE_WS" ]]; then
    local m; m="$(marker "$VOICE_WS/src/.ai_bundle_info")"
    row "상태 안내 ws" "$(tl "$VOICE_WS"), src $(src_kind "$VOICE_WS")" "설치 커밋 ${m:-표시 없음(이 스크립트 전 설치)}, 빌드 $(build_mode "$VOICE_WS"): $(built_pkgs "$VOICE_WS")"
    row "  └ 패키지 버전" "$(pkg_versions "$VOICE_WS" "${VOICE_PKGS[@]}")" "$( [[ -d "$VOICE_WS/src" ]] && compare_src "$VOICE_WS" "${VOICE_PKGS[*]}" || echo 'src 없음')"
  else row "상태 안내 ws" "없음($(tl "$VOICE_WS"))" "install이 새로 만듦"; fi
  # 객체탐지 ws(깃 방식)
  local lay; lay="$(vision_layout)"
  if [[ -d "$VISION_WS" ]]; then
    row "객체탐지 ws" "$(tl "$VISION_WS"), src $(src_kind "$VISION_WS")" "$( [[ $lay == other:* ]] && echo "✗ ${lay#other:} → install 멈춤" || echo "○ 저장소를 가리킴($lay)"), 설치 커밋 $(m="$(marker "$VISION_WS/.ai_bundle_info")"; echo "${m:-표시 없음}"), 빌드 $(build_mode "$VISION_WS"): $(built_pkgs "$VISION_WS")"
    row "  └ 패키지 버전" "$(pkg_versions "$VISION_WS" "${VISION_PKGS[@]}")" "$( [[ -d "$VISION_WS/src" ]] && compare_src "$VISION_WS" "${VISION_PKGS[*]}" || echo 'src 없음')"
  else row "객체탐지 ws" "없음($(tl "$VISION_WS"))" "✗ install 멈춤(처음 설치는 ros_ws/install.sh)"; fi
  repo_state
  local ds di; ds=$(lines "$REPO_DIRTY_STOP"); di=$(lines "$REPO_DIRTY_INFO")
  if [[ $REPO_GIT == 1 ]]; then
    row "amr_detection 저장소" "$(tl "$DET_REPO"): $REPO_DESC" "커밋 안 된 변경 ${ds}개$( ((ds)) && echo '(install 멈춤)'), ros_ws 밖 새 파일 ${di}개(참고)"
    local url lfs fx reach have
    url="$(g remote get-url origin 2>/dev/null)"
    lfs="$(git lfs version 2>/dev/null | cut -d' ' -f1)"; fx="$(g config --get lfs.fetchexclude 2>/dev/null)"
    if [[ -n "$url" ]]; then
      local out; out="$(timeout 20 git -C "$DET_REPO" ls-remote --heads origin "$br" 2>/dev/null)"; local rc=$?
      if ((rc == 0)); then reach="연결됨, 묶음 브랜치 $( [[ -n "$out" ]] && echo "있음 ${out:0:7}" || echo '없음(묶음 파일로 받음)')"
      else reach="연결 안 됨 → 묶음 파일로 받음"; fi
    else reach="origin 없음 → 묶음 파일로 받음"; fi
    g cat-file -e "$(bundle_val commit)^{commit}" 2>/dev/null && have="묶음 커밋 이미 있음" || have="묶음 커밋 아직 없음"
    row "  └ 원격·LFS" "origin ${url:-없음}, git-lfs ${lfs:-없음}${fx:+, lfs.fetchexclude=$fx}" "$reach, $have"
    row "  └ 모델 파일" "$(model_sizes)" "$( [[ -n "$(pointer_models)" ]] && echo '✗ LFS 포인터 있음' || echo '○ 실제 파일')"
  else row "amr_detection 저장소" "$REPO_DESC ($(tl "$DET_REPO"))" "✗ install 멈춤(깃 저장소여야 함)"; fi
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
  if ((ds)); then info ""; info "amr_detection 커밋 안 된 변경:"; printf '%s\n' "$REPO_DIRTY_STOP" | sed 's/^/  /'; fi
}

# ---------- install ----------
verify_bundle() {
  [[ -f "$BUNDLE/BUNDLE_INFO.txt" && -f "$BUNDLE/MANIFEST.sha256" ]] || die "묶음 파일(BUNDLE_INFO.txt·MANIFEST.sha256)이 없습니다. 묶음을 푼 폴더 안의 스크립트를 실행하세요."
  (cd "$BUNDLE" && sha256sum --quiet -c MANIFEST.sha256) || die "묶음 파일이 손상됐습니다(sha256 불일치). 다시 옮기세요."
  local p; for p in "${VOICE_PKGS[@]}" "${VISION_PKGS[@]}"; do [[ -f "$BUNDLE/ros_ws/src/$p/package.xml" ]] || die "묶음에 $p가 없습니다."; done
  [[ -n "$(bundle_val commit)" && -n "$(bundle_val branch)" ]] || die "BUNDLE_INFO.txt에 commit·branch가 없습니다."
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

stop_if_repo_dirty() {
  repo_state
  [[ $REPO_GIT == 1 ]] || die "$(tl "$DET_REPO")가 깃 저장소가 아닙니다(객체탐지는 깃으로 받음)."
  if [[ -n "$REPO_DIRTY_STOP" ]]; then
    info "$(tl "$DET_REPO")에 커밋 안 된 변경이 있습니다(IPC에서 직접 고친 것일 수 있음):"
    printf '%s\n' "$REPO_DIRTY_STOP" | sed 's/^/  /'
    info "덮어쓰지 않으려고 멈춥니다. 내용을 확인(git -C $(tl "$DET_REPO") diff)하고 사용자가 정리한 뒤 다시 실행하세요."
    die "amr_detection 저장소에 커밋 안 된 변경"
  fi
  [[ -n "$REPO_DIRTY_INFO" ]] && info "참고: ros_ws 밖 새 파일 $(lines "$REPO_DIRTY_INFO")개(건드리지 않음)"
  return 0
}

fetch_commit() {  # 묶음 커밋을 저장소에 들여옴. 출력: 받은 곳
  local c br; c="$(bundle_val commit)"; br="$(bundle_val branch)"
  if g cat-file -e "$c^{commit}" 2>/dev/null; then echo "이미 있음"; return 0; fi
  if [[ "$GIT_SOURCE" != bundle ]] && g remote get-url origin >/dev/null 2>&1; then
    if timeout 300 git -C "$DET_REPO" fetch -q origin "+refs/heads/$br:refs/remotes/origin/$br" >&2 && g cat-file -e "$c^{commit}" 2>/dev/null; then
      echo "origin"; return 0
    fi
    info "origin에서 받지 못함(연결·인증 또는 브랜치 없음)." >&2
  fi
  [[ "$GIT_SOURCE" == origin ]] && return 1
  [[ -f "$GIT_BUNDLE" ]] || { info "묶음 파일도 없음: $GIT_BUNDLE" >&2; return 1; }
  if git -C "$DET_REPO" fetch -q "$GIT_BUNDLE" "refs/heads/$br" >&2 && g cat-file -e "$c^{commit}" 2>/dev/null; then
    echo "묶음 파일(amr_detection.bundle)"; return 0
  fi
  return 1
}

fix_lfs_models() {  # checkout 뒤 모델이 포인터면 git lfs pull, 안 되면 묶음의 실제 파일로(내용 sha256 = 포인터 oid 확인)
  local left; left="$(pointer_models)"
  [[ -z "$left" ]] && { echo "실제 파일"; return 0; }
  if git lfs version >/dev/null 2>&1; then
    timeout 300 git -C "$DET_REPO" lfs pull -I "$MODEL_DIR_REL/**" >&2 || true
    left="$(pointer_models)"; [[ -z "$left" ]] && { echo "git lfs pull로 받음"; return 0; }
  fi
  local f rel oid rels=()
  for f in $left; do
    rel="${f#"$DET_REPO"/}"; oid="$(sed -n 's/^oid sha256://p' "$f")"
    [[ -f "$BUNDLE/$rel" && "$(sha256sum "$BUNDLE/$rel" | cut -d' ' -f1)" == "$oid" ]] || { info "묶음에도 맞는 모델 없음: $rel" >&2; return 1; }
    cp "$BUNDLE/$rel" "$f" || return 1
    rels+=("$rel")
  done
  # 내용은 커밋과 같지만(LFS clean 필터 기준) 크기가 바뀌어 git status가 "고침"으로 봄 → 내용이 같을 때만 색인 정보만 새로 씀
  if git -C "$DET_REPO" diff --quiet -- "${rels[@]}"; then git -C "$DET_REPO" add -- "${rels[@]}"
  else info "주의: git-lfs 설정이 없어 모델이 '고친 파일'로 보임(내용은 커밋의 LFS 파일과 같음)" >&2; fi
  echo "묶음의 실제 파일로 채움"
}

colcon_cmd() { if "$PY" -c 'import colcon_core' 2>/dev/null; then echo "$PY -m colcon"; else echo colcon; fi; }

build_ws() {  # build_ws <ws> <mode> <로그> <패키지...>
  local ws="$1" mode="$2" log="$3"; shift 3
  local sym=(); [[ "$mode" == symlink ]] && sym=(--symlink-install)
  info "빌드: $(tl "$ws") ($mode) $*"
  ( cd "$ws" && ros_env && nice -n 19 $(colcon_cmd) build "${sym[@]}" --packages-select "$@" \
      --cmake-args "-DPython3_EXECUTABLE=$PY" ) >"$log" 2>&1
  local rc=$?
  tail -3 "$log" | sed 's/^/  /'
  return $rc
}

write_meta() {  # write_meta <dir> <ws> [추가 줄...]
  local d="$1" ws="$2"; shift 2
  mkdir -p "$d"
  { echo "path=$ws"; echo "existed=$([[ -d "$ws" ]] && echo 1 || echo 0)"
    echo "src_kind=$(src_kind "$ws")"; echo "mode=$(build_mode "$ws")"; echo "pkgs=$(built_pkgs "$ws")"
    printf '%s\n' "$@"; } > "$d/META"
}

move_out() {  # move_out <ws> <대상 폴더> <이름...> : 있으면 옮김
  local ws="$1" d="$2" x; shift 2
  mkdir -p "$d"
  for x in "$@"; do
    if [[ -e "$ws/$x" || -L "$ws/$x" ]]; then mv "$ws/$x" "$d/$x" || die "옮기기 실패: $ws/$x"; fi
  done
}

meta() { sed -n "s/^$2=//p" "$1/META" | head -1; }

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
  local c; c="$(bundle_val commit)"
  [[ "$(g rev-parse HEAD 2>/dev/null)" == "$c" && "$(g branch --show-current)" == "$(bundle_val branch)" ]] \
    && ok "저장소 $(bundle_val branch) ${c:0:7}" || ng "저장소 커밋이 묶음과 다름: $(g branch --show-current) $(g rev-parse --short HEAD)"
  [[ -z "$(GIT_OPTIONAL_LOCKS=0 g status --porcelain --untracked-files=no 2>/dev/null)" ]] && ok "저장소 깨끗(추적 파일 변경 없음)" || ng "저장소에 변경 생김: $(g status --porcelain --untracked-files=no | head -3 | tr '\n' ' ')"
  [[ -z "$(pointer_models)" ]] && ok "모델 실제 파일($(model_sizes))" || ng "모델이 LFS 포인터로 남음: $(pointer_models | tr '\n' ' ')"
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
  [[ "$(build_mode "$VISION_WS")" == symlink ]] && ok "객체탐지 symlink 설치(설정 파일이 저장소를 가리킴)" || ng "객체탐지 symlink 설치 아님"
  local exe="$VISION_WS/install/amr_camera_bridge/lib/amr_camera_bridge/camera_bridge"
  [[ -x "$exe" ]] && ok "다리 노드 실행 파일 $(tl "$exe")" || ng "다리 노드 실행 파일 없음"
  [[ -f "$VISION_WS/install/amr_camera_bridge/share/amr_camera_bridge/launch/camera_bridge.launch.py" ]] && ok "camera_bridge.launch.py" || ng "camera_bridge.launch.py 없음"
  local bshare="$VISION_WS/install/amr_ai_bringup/share/amr_ai_bringup"
  [[ -f "$bshare/launch/amr02_ai.launch.py" && -f "$bshare/scripts/ai_env.bash" && -f "$bshare/scripts/ai_console.py" ]]     && ok "AI 묶음 실행 amr02_ai.launch.py·ai_env.bash" || ng "AI 묶음 실행(amr_ai_bringup) 파일 없음"
  local vp; vp="$(vision_python)"
  out="$( ros_env; set +u; source "$VISION_WS/install/setup.bash"; set -u
    "$vp" -c 'import amr_vision.display, amr_vision.robot_config, amr_vision.node, amr_camera_bridge.node, amr_vision_msgs.msg, amr_ai_bringup.plan; print("OK")' 2>&1 | tail -1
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
  local bc c br; bc="$(bundle_val commit_short)"; c="$(bundle_val commit)"; br="$(bundle_val branch)"
  info "묶음 $(bundle_val bundle) ($br, 커밋 $bc) 설치 시작 — $(date '+%F %T')"
  stop_if_ai_running
  [[ -d "$VISION_WS" ]] || die "객체탐지 ws가 없습니다: $(tl "$VISION_WS") (처음 설치는 ros_ws/install.sh)"
  local lay; lay="$(vision_layout)"
  [[ $lay == other:* ]] && die "객체탐지 ws/src가 $(tl "$DET_REPO")/ros_ws/src를 가리키지 않습니다: ${lay#other:}"
  stop_if_repo_dirty
  local old_branch="$REPO_BRANCH" old_commit="$REPO_COMMIT"
  # 1) 받기(작업 파일은 안 바뀜)
  local from; from="$(fetch_commit)" || die "묶음 커밋 $bc를 받지 못했습니다(origin·묶음 파일 모두 실패). 아무것도 바꾸지 않았습니다."
  info "묶음 커밋 받기: $from"
  # 2) 백업 기록
  local bk="$BACKUP_ROOT/$(date +%Y%m%d_%H%M%S)"
  mkdir -p "$bk" || die "백업 폴더를 만들 수 없습니다: $bk"
  cp "$BUNDLE/BUNDLE_INFO.txt" "$bk/INSTALLED_BUNDLE.txt"
  local added="" p
  if [[ $lay == pkglinks ]]; then
    for p in "${VISION_PKGS[@]}"; do [[ -e "$VISION_WS/src/$p" || -L "$VISION_WS/src/$p" ]] || added+="${added:+ }$p"; done
  fi
  write_meta "$bk/voice" "$VOICE_WS"
  write_meta "$bk/vision" "$VISION_WS" "layout=$lay" "repo=$DET_REPO" "repo_branch=$old_branch" "repo_commit=$old_commit" "added_links=$added"
  info "백업: $(tl "$bk") — 객체탐지 예전 저장소 ${old_branch:-(브랜치 아님)} ${old_commit:0:7}, 두 ws의 build·install·log와 상태 안내 src를 옮김(지우지 않음)"
  # 3) 객체탐지 저장소 checkout(LFS 내려받기는 미룸: 바뀐 LFS는 번역 모델뿐, 객체탐지 모델은 아래에서 확인)
  GIT_LFS_SKIP_SMUDGE=1 git -C "$DET_REPO" checkout -q -B "$br" "$c" \
    || die "git checkout 실패(저장소는 예전 ${old_commit:0:7} 그대로일 수 있음). 되돌리려면: bash $0 rollback $bk"
  local lfsr; lfsr="$(fix_lfs_models)" || die "객체탐지 모델을 채우지 못했습니다. 되돌리려면: bash $0 rollback $bk"
  info "저장소: $br ${c:0:7}로 바꿈, 모델: $lfsr"
  # 4) ws 정리: build·install·log 옮김, 패키지별 링크면 다리 노드 링크 추가
  move_out "$VISION_WS" "$bk/vision" build install log .ai_bundle_info
  for p in $added; do ln -s "$(readlink -f "$DET_REPO/ros_ws/src")/$p" "$VISION_WS/src/$p"; done
  move_out "$VOICE_WS" "$bk/voice" src build install log
  mkdir -p "$VOICE_WS/src"
  local p; for p in "${VOICE_PKGS[@]}"; do cp -a "$BUNDLE/ros_ws/src/$p" "$VOICE_WS/src/" || die "복사 실패: $p. 되돌리려면: bash $0 rollback $bk"; done
  cp "$BUNDLE/BUNDLE_INFO.txt" "$VOICE_WS/src/.ai_bundle_info"
  cp "$BUNDLE/BUNDLE_INFO.txt" "$VISION_WS/.ai_bundle_info"
  # 5) 빌드
  local vmode fail=0; vmode="$(meta "$bk/voice" mode)"; [[ "$vmode" == none || -z "$vmode" ]] && vmode=copy
  build_ws "$VOICE_WS" "$vmode" "$bk/build_voice.log" "${VOICE_PKGS[@]}" || fail=1
  build_ws "$VISION_WS" symlink "$bk/build_vision.log" "${VISION_PKGS[@]}" || fail=1
  if ((fail)); then
    info "빌드 실패. 로그: $(tl "$bk")/build_*.log"
    die "되돌리려면: bash $0 rollback $bk"
  fi
  verify_install
  info ""
  info "설치 끝: 확인 ○ ${V_OK}개, ✗ ${V_NG}개. 백업 $(tl "$bk")"
  info "되돌리기: bash $0 rollback $bk"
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
  info "되돌리기: $(tl "$bk") — $(date '+%F %T')"
  stop_if_ai_running
  local vd="$bk/vision" ob oc
  ob="$(meta "$vd" repo_branch)"; oc="$(meta "$vd" repo_commit)"
  [[ -n "$oc" ]] || die "META에 예전 저장소 커밋이 없습니다: $vd"
  repo_state
  if [[ -n "$REPO_DIRTY_STOP" ]]; then
    printf '%s\n' "$REPO_DIRTY_STOP" | sed 's/^/  /'
    die "$(tl "$DET_REPO")에 커밋 안 된 변경이 있어 되돌리지 않습니다(설치 뒤 고친 것). 사용자가 정리한 뒤 다시."
  fi
  local now; now="$(date +%Y%m%d_%H%M%S)"; local rp="$bk/replaced_$now" fail=0 x
  # 객체탐지: 저장소를 예전 브랜치·커밋으로, ws build·install·log를 예전 것으로
  if [[ -n "$ob" ]]; then GIT_LFS_SKIP_SMUDGE=1 git -C "$DET_REPO" checkout -q -B "$ob" "$oc"
  else GIT_LFS_SKIP_SMUDGE=1 git -C "$DET_REPO" checkout -q --detach "$oc"; fi || die "예전 커밋 ${oc:0:7} checkout 실패"
  local lfsr; lfsr="$(fix_lfs_models)" || info "주의: 예전 커밋의 모델이 LFS 포인터로 남음(git lfs pull 필요)"
  local ws; ws="$(meta "$vd" path)"
  move_out "$ws" "$rp/vision" build install log .ai_bundle_info
  for x in $(meta "$vd" added_links); do [[ -L "$ws/src/$x" ]] && mv "$ws/src/$x" "$rp/vision/link_$x"; done
  for x in build install log; do [[ -e "$vd/$x" ]] && { mv "$vd/$x" "$ws/$x" || die "되돌리기 실패: $x"; }; done
  info "vision: 저장소 ${ob:-(브랜치 아님)} ${oc:0:7}로, ws 빌드 결과 예전 것으로 (모델: ${lfsr:-확인 필요})"
  local pk; pk="$(meta "$vd" pkgs)"
  if [[ -n "$pk" && "$(meta "$vd" mode)" != none ]]; then
    build_ws "$ws" "$(meta "$vd" mode)" "$bk/rebuild_vision_$now.log" $pk || { fail=1; info "  다시 빌드 실패: $(tl "$bk")/rebuild_vision_$now.log"; }
  fi
  # 상태 안내: src·build·install·log 통째로 예전 것으로
  local sd="$bk/voice"; ws="$(meta "$sd" path)"
  move_out "$ws" "$rp/voice" src build install log
  for x in src build install log; do [[ -e "$sd/$x" || -L "$sd/$x" ]] && { mkdir -p "$ws"; mv "$sd/$x" "$ws/$x" || die "되돌리기 실패: $x"; }; done
  info "voice: 예전 것으로 되돌림 ($(tl "$ws"), src $(meta "$sd" src_kind))"
  pk="$(meta "$sd" pkgs)"
  if [[ -n "$pk" && "$(meta "$sd" mode)" != none ]]; then
    build_ws "$ws" "$(meta "$sd" mode)" "$bk/rebuild_voice_$now.log" $pk || { fail=1; info "  다시 빌드 실패: $(tl "$bk")/rebuild_voice_$now.log"; }
  fi
  echo "$now" > "$bk/RESTORED_AT"
  info ""
  ((fail)) && die "되돌렸지만 다시 빌드가 실패했습니다. 위 로그를 보세요."
  info "되돌리기 끝. 새 설치본(상태 안내 src·두 ws 빌드 결과)은 $(tl "$rp")/에 있습니다. 저장소의 $(bundle_val branch) 브랜치는 남겨 둠."
}

case "$MODE" in
  check) do_check ;;
  install) do_install ;;
  rollback) do_rollback "${2:-}" ;;
  *) echo "사용법: bash $0 check | install | rollback [백업폴더]" >&2; exit 2 ;;
esac
