#!/usr/bin/env bash
set -euo pipefail

mkdir -p weeks/week03/report

for f in data/*.log; do
    name=$(basename "$f" .log)

    echo "正在处理：$f"

    if ! bash weeks/week02/pipeline.sh "$f" \
        > "weeks/week03/report/$name.txt"; then

        echo "失败：$f" >&2
        exit 1
    fi
done

echo "全部完成"