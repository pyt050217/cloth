"""core：业务规则唯一归属地。

约束：不得 import 任何 Web 框架、数据库、网络或模型（fastapi、psycopg、
asyncpg、sqlite3、requests、httpx、openai、sqlalchemy 等），也不得 import
app.ai / app.db / app.api。

W10 按 ``weeks/week09/test-plan.md`` §2.1 建立接口骨架模块：garments.py、
candidates.py、requests.py、outfits.py、locations.py、wear_events.py、
wear_stats.py。骨架阶段只声明冻结签名与结果结构，业务规则尚未实现
（调用抛 ``NotImplementedError``），不返回伪造结果。
"""


def ping() -> str:
    """最小纯函数：无输入、无副作用，供 CLI 冒烟检查与测试使用。"""
    return "ok"
