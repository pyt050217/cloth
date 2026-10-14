import sys

def load(path):
    values = []
    for line in open(path):
        try:
            values.append(float(line))
        except Exception:
            pass
    return values

def mean(xs):
    return sum(xs) / len(xs)

def variance(xs):
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1)

if __name__ == "__main__":
    xs = load(sys.argv[1])
    print(f"n={len(xs)} mean={mean(xs):.3f} var={variance(xs):.3f}")
