#!/bin/bash
# 경우 하나 결과를 개발 PC로(큰 녹화 폴더 빼고): bash fetch_case.sh <경우 이름> <결과 폴더>
N=$1; R=$2
mkdir -p $R/lap_$N $R/jet_$N
ssh -o BatchMode=yes amr@192.168.0.17 "cd ~/amr_status_voice_rehearsal/md_$N && tar czf - --exclude=./ipc --exclude=./ipc/record . \$(ls ipc/*.jsonl 2>/dev/null)" | tar xzf - -C $R/lap_$N
ssh -o BatchMode=yes hana@192.168.0.26 "cd ~/amr_status_rehearsal_20261207/mdoc/$N && tar czf - ." | tar xzf - -C $R/jet_$N
echo "$N: $(ls $R/lap_$N | wc -l) lap files, $(ls $R/jet_$N | wc -l) jet files"
