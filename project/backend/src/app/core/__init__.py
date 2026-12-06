"""core：业务规则唯一归属地。

约束：不得 import 任何 Web 框架、数据库、网络或模型（fastapi、psycopg、
asyncpg、sqlite3、requests、httpx、openai、sqlalchemy 等），也不得 import
app.ai / app.db / app.api。

骨架阶段只放一个最小纯函数；真正的衣物/地点/候选集/穿搭规则后续按
docs/design.md 的模块清单（garments.py、locations.py、candidates.py、
activities.py、outfits.py、profile.py）加入。
"""


def ping() -> str:
    """最小纯函数：无输入、无副作用，供 CLI 冒烟检查与测试使用。"""
    return "ok"
