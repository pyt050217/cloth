import sys
import math
import argparse
import json

def load(path):
    values = []
    for lineno, line in enumerate(open(path), start=1):
        line = line.strip()
        if not line:
            continue  # 空行静默跳过
        try:
            token = line
            # 欧洲写法：逗号当小数点，点当千分位；如 3,5 -> 3.5，1.234,5 -> 1234.5
            if "," in token:
                token = token.replace(".", "").replace(",", ".")
            value = float(token)
            if not math.isfinite(value):
                raise ValueError  # nan/inf 不算可用数据
            values.append(value)
        except ValueError:
            print(f"WARN 第{lineno}行: {line}", file=sys.stderr)
    return values

def mean(xs):
    return sum(xs) / len(xs)

def variance(xs):
    if len(xs) < 2:
        return 0.0  # 只有一个数据时样本方差按 0 处理，避免除以 0
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)

def median(xs):
    if not xs:
        raise ValueError("median() 需要至少一个数据")  # 空输入无定义，显式报错而不是 IndexError
    s = sorted(xs)
    mid = len(s) // 2
    if len(s) % 2:
        return s[mid]  # 奇数个：取正中间
    return (s[mid - 1] + s[mid]) / 2  # 偶数个：取中间两个的平均

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    parser.add_argument("--precision", type=int, default=3, help="小数位数（默认 3）")
    parser.add_argument("--median", action="store_true", help="输出中位数")
    args = parser.parse_args()
    xs = load(args.path)
    if not xs:
        print("没有可用数据", file=sys.stderr)
        sys.exit(2)
    if args.json:
        result = {"n": len(xs), "mean": round(mean(xs), args.precision), "var": round(variance(xs), args.precision)}
        if args.median:
            result["median"] = round(median(xs), args.precision)
        print(json.dumps(result))
    else:
        out = f"n={len(xs)} mean={mean(xs):.{args.precision}f} var={variance(xs):.{args.precision}f}"
        if args.median:
            out += f" median={median(xs):.{args.precision}f}"
        print(out)
