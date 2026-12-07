#!/bin/zsh
# Снимки всех окон во всех профилях и темах: docs/ux/tools/run_profiles.sh [папка] [аргументы capture_screens.py]
# Пример: docs/ux/tools/run_profiles.sh /tmp/lkm-shots --profile fhd150 --theme dark
REPO=${REPO:-$(cd "$(dirname "$0")/../../.." && pwd)}
OUT=${1:-${UX_WORKDIR:-${TMPDIR:-/tmp}/lkm-ux}/shots}
shift 2>/dev/null
if [[ -z $PY ]]; then [[ -x $REPO/.venv/bin/python ]] && PY=$REPO/.venv/bin/python || PY=python3; fi
cd "$REPO" && exec $PY docs/ux/tools/capture_screens.py --out "$OUT" "$@"
