import sys
import math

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
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)

if __name__ == "__main__":
    xs = load(sys.argv[1])
    if not xs:
        print("没有可用数据", file=sys.stderr)
        sys.exit(2)
    print(f"n={len(xs)} mean={mean(xs):.3f} var={variance(xs):.3f}")
