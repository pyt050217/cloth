"""版本化迁移脚本目录。

`schema.sql` 只负责初次初始化；之后任何 DDL 变更都必须在此新增
`NNN_描述.sql`，由 `python -m app migrate` 按版本执行。
"""
