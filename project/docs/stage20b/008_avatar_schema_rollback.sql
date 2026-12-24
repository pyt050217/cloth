-- 008_avatar_schema_rollback.sql  （测试库回滚演练脚本；不执行于生产）
-- 对应 backend/src/app/db/migrations/008_avatar_schema.sql。
--
-- 注意：
--   * 项目迁移框架是前向迁移；生产回滚应恢复迁移前的 backup-db 备份，而不是直接执行本文件。
--   * 本文件供测试库/演练验证「008 只新增对象、可干净撤销」。
--   * 执行前必须确认没有 avatar 业务数据需要保留；生产库禁止直接运行。
--   * 回滚后 schema_migrations 中 008 记录需按演练流程处理（测试库中删除记录，使可再次升级）。

begin;

-- 1. 撤销删除队列 reason 扩展，恢复 005 的取值集合。
--    若已有 avatar_* 队列行需先处理（删除或迁移），否则 ALTER 会失败并整体回滚。
alter table photo_file_deletions
    drop constraint if exists photo_file_deletions_avatar_path_check;
alter table photo_file_deletions
    drop constraint if exists photo_file_deletions_reason_check;

alter table photo_file_deletions
    add constraint photo_file_deletions_reason_check
    check (reason in ('expired', 'cancelled', 'consumed', 'orphan', 'garment_deleted'));

-- 2. 按依赖顺序删除新增表（子表 → 父表）。
drop table if exists avatar_fit_jobs cascade;
drop table if exists avatar_assets cascade;
drop table if exists avatar_version_photos cascade;
drop table if exists avatar_versions cascade;
drop table if exists avatar_photos cascade;
drop table if exists avatars cascade;

-- 3. 仅测试/演练：移除迁移版本记录（生产通过备份恢复，不执行本句）。
-- delete from schema_migrations where version = '008_avatar_schema.sql';

commit;
