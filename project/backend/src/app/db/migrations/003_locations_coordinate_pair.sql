-- 003_locations_coordinate_pair.sql
-- 目的：修好地点坐标约束，禁止「半对坐标」。
--
-- 原约束（schema.sql 初版）：
--   check ((latitude is null and longitude is null)
--          or (latitude between -90 and 90 and longitude between -180 and 180))
-- 当其中一个为 NULL、另一个非 NULL 时，后半段求值为 NULL，而 CHECK 对 NULL
-- 一律放行，于是数据库允许「只有经度」或「只有纬度」。应用层已拦截，但约束
-- 本身必须成立，否则绕过接口写库的数据会污染天气查询。
--
-- 新约束显式要求：要么两者同时为空，要么两者同时落在合法范围内。
-- 旧的 `null between ...` 陷阱用 `is not null` 显式前置于范围比较来消除。
--
-- 数据口径（MVD §11.5 Fail Closed）：不自动修改任何已有数据；若库中已存在
-- 半对坐标，添加约束会失败并整体回滚，迁移不记为已应用，由人决定怎么处理。
--
-- 可重复执行：先 drop ... if exists 再创建。

begin;

alter table if exists locations
    drop constraint if exists locations_coordinate_pair;

alter table if exists locations
    drop constraint if exists locations_coordinate_pair_not_half;

alter table if exists locations
    add constraint locations_coordinate_pair_not_half check (
        (latitude is null and longitude is null)
        or (
            latitude is not null
            and longitude is not null
            and latitude between -90 and 90
            and longitude between -180 and 180
        )
    );

commit;
