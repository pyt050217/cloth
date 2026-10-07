#!/usr/bin/env bash

set -euo pipefail
LOG="${1:-app.log}"

echo "== 各级别数量 =="

grep -oE "INFO|WARN|ERROR" "$LOG" | sort | uniq -c | sort -nr


echo "== ERROR最多模块 =="

grep ERROR "$LOG" | awk '{print $4}' | sort | uniq -c | sort -nr | head -3


echo "== 总行数 =="

wc -l "$LOG"
