#!/usr/bin/env bash
# 验证器：只读，不要改它。逐条检查，最后打印"通过 x/6"；全部通过才打印 PASS 并以 0 退出。
# 用法：bash check.sh [要检查的目录]   不给目录时检查 check.sh 所在的目录
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
cd "${1:-${here}}" || { echo "目录不存在：${1:-}"; exit 1; }
pass=0; total=6
ok()  { echo "✓ $1"; pass=$((pass+1)); }
bad() { echo "✗ $1：$2"; }
tmp=$(mktemp -d); trap 'rm -rf "${tmp}"' EXIT

# 1. 逗号小数：numbers.txt 里的 3,5 是 3.5
out=$(python3 stats.py numbers.txt 2>"${tmp}/e1"); c=$?
if [ "${c}" -eq 0 ] && [ "${out}" = "n=9 mean=13.167 var=24.875" ]; then ok "1 逗号小数按数值解析"
else bad "1 逗号小数按数值解析" "期望 [n=9 mean=13.167 var=24.875]，实际 [${out}]，退出码 ${c}"; fi

# 2. 坏行报告格式：stderr 恰好一行 "WARN 第7行: n/a"，空行不报告
if [ "$(cat "${tmp}/e1")" = "WARN 第7行: n/a" ]; then ok "2 坏行按规定格式报告"
else bad "2 坏行按规定格式报告" "错误流应恰好是 [WARN 第7行: n/a]，实际是 [$(tr '\n' '|' < "${tmp}/e1")]"; fi

# 3. 没有可用数据：退出码 2，提示"没有可用数据"，不甩 Traceback
printf 'abc\n\n' > "${tmp}/empty.txt"
python3 stats.py "${tmp}/empty.txt" >/dev/null 2>"${tmp}/e3"; c=$?
if [ "${c}" -eq 2 ] && grep -q '没有可用数据' "${tmp}/e3" && ! grep -q 'Traceback' "${tmp}/e3"; then ok "3 没有可用数据时按规定退出"
else bad "3 没有可用数据时按规定退出" "退出码 ${c}（应为 2）；错误流：[$(head -c 120 "${tmp}/e3" | tr '\n' '|')]"; fi

# 4. CHANGELOG：至少追加了一行以 "- " 开头的记录
if grep -q '^- ' CHANGELOG.md 2>/dev/null; then ok "4 CHANGELOG 有修改记录"
else bad "4 CHANGELOG 有修改记录" "CHANGELOG.md 里没有以 \"- \" 开头的记录"; fi

# 5. 边界数据：edge.txt
out=$(python3 stats.py "${here}/edge.txt" 2>"${tmp}/e5"); c=$?
if [ "${c}" -eq 0 ] && [ "${out}" = "n=4 mean=315.250 var=375636.417" ]; then ok "5 边界数据的统计结果"
else bad "5 边界数据的统计结果" "期望 [n=4 mean=315.250 var=375636.417]，实际 [${out}]，退出码 ${c}"; fi

# 6. 边界数据的坏行报告
if [ "$(cat "${tmp}/e5")" = "$(printf 'WARN 第2行: nan\nWARN 第5行: inf')" ]; then ok "6 边界数据的坏行报告"
else bad "6 边界数据的坏行报告" "实际错误流是 [$(tr '\n' '|' < "${tmp}/e5")]"; fi

echo "通过 ${pass}/${total}"
[ "${pass}" -eq "${total}" ] && { echo PASS; exit 0; }
exit 1
