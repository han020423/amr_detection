#!/usr/bin/env bash
# AMR-02 IPC에 넣을 AI 묶음(tar.gz)을 개발 PC에서 만든다. GitHub 푸시 없이 scp로 옮긴다.
#
#   bash deploy/ipc_amr02/make_bundle.sh [커밋(기본 HEAD)] [출력 폴더(기본 dist/ipc_amr02)]
#
# - 커밋에 들어 있는 파일만 넣는다(git archive). 작업 중인 미커밋 파일은 들어가지 않는다.
# - 모델(LFS)은 실제 파일로 들어가야 한다. git-lfs가 있는 셸(Windows Git Bash)에서 실행한다.
# - 묶음 안 BUNDLE_INFO.txt에 커밋 번호, MANIFEST.sha256에 파일별 sha256을 적는다.
# 넣는 것: ros_ws/src의 상태 안내 3개(amr_llm_msgs·amr_status_voice·amr_voice_tts),
#          객체탐지 3개(amr_vision_msgs·amr_vision·amr_camera_bridge), deploy/ipc_amr02(설치 스크립트·문서).
set -euo pipefail
repo="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
cd "$repo"
ref="${1:-HEAD}"
out="${2:-dist/ipc_amr02}"
commit="$(git rev-parse --verify "${ref}^{commit}")"
short="${commit:0:7}"
name="amr_ai_ipc_$(date +%Y%m%d)_${short}"
paths=(ros_ws/src/amr_llm_msgs ros_ws/src/amr_status_voice ros_ws/src/amr_voice_tts
       ros_ws/src/amr_vision_msgs ros_ws/src/amr_vision ros_ws/src/amr_camera_bridge deploy/ipc_amr02)
for p in "${paths[@]}"; do
  git cat-file -e "${commit}:${p}" 2>/dev/null || { echo "커밋 ${short}에 ${p}가 없습니다." >&2; exit 1; }
done
if [[ -n "$(git status --porcelain -- "${paths[@]}")" && "$ref" == HEAD ]]; then
  echo "주의: 위 경로에 커밋 안 된 변경이 있습니다. 묶음에는 커밋 ${short} 내용만 들어갑니다." >&2
fi
mkdir -p "$out"
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
git archive --format=tar --prefix="${name}/" "$commit" -- "${paths[@]}" | tar -x -C "$stage"
cd "$stage/$name"
# LFS 포인터가 남아 있으면 모델이 빠진 것 → 중단
if grep -rlI --include='*.bin' '^version https://git-lfs' . >/dev/null 2>&1; then
  echo "모델이 LFS 포인터로 남았습니다(git-lfs 없는 셸?). Windows Git Bash에서 다시 실행하세요:" >&2
  grep -rlI --include='*.bin' '^version https://git-lfs' . >&2; exit 1
fi
{
  echo "bundle=${name}"
  echo "commit=${commit}"
  echo "commit_short=${short}"
  echo "commit_subject=$(git -C "$repo" log -1 --format=%s "$commit" | head -c 200)"
  echo "commit_date=$(git -C "$repo" log -1 --format=%ci "$commit")"
  echo "branch=$(git -C "$repo" branch --show-current 2>/dev/null || true)"
  echo "made_at=$(date '+%Y-%m-%d %H:%M:%S %z')"
  echo "voice_pkgs=amr_llm_msgs amr_status_voice amr_voice_tts"
  echo "vision_pkgs=amr_vision_msgs amr_vision amr_camera_bridge"
} > BUNDLE_INFO.txt
find . -type f ! -name MANIFEST.sha256 -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > MANIFEST.sha256
cd "$stage"
tar -czf "${name}.tar.gz" "$name"
cd "$repo"
mv "$stage/${name}.tar.gz" "$out/"
size="$(du -h "$out/${name}.tar.gz" | cut -f1)"
echo "만듦: $out/${name}.tar.gz (${size}, 커밋 ${short})"
echo "옮기기: scp $out/${name}.tar.gz <IPC 사용자>@<IPC 주소>:~/"
echo "IPC에서: tar xzf ${name}.tar.gz && bash ${name}/deploy/ipc_amr02/ipc_ai_install.sh check"
