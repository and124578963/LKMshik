#!/bin/zsh
S=${UX_WORKDIR:-${TMPDIR:-/tmp}/lkm-ux}   # рабочая папка (копии репо и снимки)
REPO=${REPO:-$(cd "$(dirname "$0")/../../.." && pwd)}
mkdir -p $S
PY=${PY:-$REPO/.venv/bin/python}
run() {
  name=$1; w=$2; h=$3; sf=$4
  rm -rf $S/run_$name $S/out_$name
  rsync -a --exclude .git --exclude site --exclude docs --exclude configuration --exclude .venv --exclude .claude --exclude backup $REPO/ $S/run_$name/
  (cd $S/run_$name && QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=$sf $PY $REPO/docs/ux/tools/capture_screens.py $name $w $h $S/out_$name >/dev/null 2>&1)
  echo "$name: $(ls $S/out_$name | wc -l) files, errors: $(grep -c ERROR $S/out_$name/_log.txt)"
}
for p in "$@"; do
  run ${=p}
done
