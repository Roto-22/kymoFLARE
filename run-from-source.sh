#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
export KYMOFLARE_HOME="${KYMOFLARE_HOME:-$HOME/kymoFLARE}"
cd "$ROOT"
exec python3 -m flamefront "$@"
