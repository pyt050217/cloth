import random
from datetime import datetime, timedelta

levels = ["INFO", "WARN", "ERROR"]
modules = ["auth", "db", "api", "cache"]

start = datetime(2026, 9, 8, 10, 0, 0)

logs = []

# 保证 ERROR 至少15行
error_lines = set(random.sample(range(200), 20))

for i in range(200):
    time = start + timedelta(seconds=random.randint(0, 86400))

    if i in error_lines:
        level = "ERROR"
    else:
        level = random.choice(["INFO", "WARN"])

    module = random.choice(modules)

    request_id = 1000 + i

    line = (
        f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
        f"{level} "
        f"{module} "
        f"request_id={request_id}"
    )

    logs.append(line)


with open("app.log", "w") as f:
    f.write("\n".join(logs))
