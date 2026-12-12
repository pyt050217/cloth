-- 005_garment_photo_deletion_reason.sql
-- 目的：允许「衣物被删除后，其正式照片进入删除队列」。
--
-- 背景：
--   `photo_file_deletions.reason` 原本只允许 expired / cancelled / consumed /
--   orphan，清理流程据此拒绝删除 `garments/` 下的正式照片（MVD D21）。
--   但衣物本身可以软删除，删除后它的正式照片不再有任何引用；若不入队，
--   这些文件会成为**永久孤儿**。
--
-- 本迁移只做一件事：把 `garment_deleted` 加入允许的 reason 集合。
--   * 不修改任何已有行；
--   * 不改动其它约束与索引；
--   * 可重复执行（先 drop if exists 再 add）。
--
-- 安全边界不放松：清理流程仍只允许「reason = garment_deleted」的队列行
-- 删除正式照片；其它 reason 依旧拒绝（由 `storage.photos` 与清理代码保证）。

begin;

alter table photo_file_deletions
    drop constraint if exists photo_file_deletions_reason_check;

alter table photo_file_deletions
    add constraint photo_file_deletions_reason_check
    check (reason in ('expired', 'cancelled', 'consumed', 'orphan', 'garment_deleted'));

commit;
