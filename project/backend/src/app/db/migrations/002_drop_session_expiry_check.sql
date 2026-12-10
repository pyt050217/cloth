-- 002_drop_session_expiry_check.sql
-- 原因：`sessions_expiry_after_creation` 只在**写入瞬间**成立，却让
--       「已过期的会话」无法写入（INSERT 与 UPDATE 都被 CHECK 拦住），
--       导致会话过期与清理逻辑无法测试，也无法导入历史数据。
--       「过期时间晚于创建时间」由应用层保证（MVD R6：7 天绝对过期），
--       不需要数据库在这一刻做一次性校验。
-- 本迁移只删除约束，不动任何数据。
-- `alter table if exists`：升级从未包含 sessions 表的旧结构时也不报错。

begin;

alter table if exists sessions
    drop constraint if exists sessions_expiry_after_creation;

commit;
