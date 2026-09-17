#!/usr/bin/env bash

set -euo pipefail


echo "== 各级别数量 =="

grep -oE "INFO|WARN|ERROR" app.log | sort | uniq -c | sort -nr


echo "== ERROR最多模块 =="

grep ERROR app.log | awk '{print $4}' | sort | uniq -c | sort -nr | head -3


echo "== 总行数 =="

wc -l app.log
