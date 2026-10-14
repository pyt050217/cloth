import sys

def load(path):
    values = []
    for lineno, line in enumerate(open(path), start=1):
        line = line.strip()
        if not line:
            continue  # 空行静默跳过
        try:
            # 欧洲写法：逗号当小数点，3,5 即 3.5
            values.append(float(line.replace(",", ".")))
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
