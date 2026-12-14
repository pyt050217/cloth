-- 007_garment_category_expansion.sql
-- 目的：把衣物品类从 top/bottom/dress/shoes 扩展为
--       top/bottom/dress/shoes/outerwear/bag/accessories。
--
-- 背景（个人虚拟形象 + Outfit Composition）：
--   右侧搭配面板需要区分外套、包与配饰；这些在数据库 CHECK 约束里不存在。
--   原有四类的语义与外观完全不变，只是**追加**合法取值。
--
-- 安全性：
--   * 只替换 CHECK 约束，不修改任何已有行、不删表、不动数据。
--   * 可重复执行（先 drop if exists 再 add）。
--   * 已存在衣物全部落在新集合内，约束必然成立，迁移不会失败回滚。
--
-- 注意：本迁移不改变穿搭结构规则（core/looks.py）。新品类在穿搭校验中
-- 属于「附加单品」，不会让「上衣 + 下装」这类既有结构失效；规则改动在代码层，
-- 由单元测试保护。

begin;

alter table garments
    drop constraint if exists garments_category_check;

alter table garments
    add constraint garments_category_check
    check (category in ('top', 'bottom', 'dress', 'shoes',
                        'outerwear', 'bag', 'accessories'));

-- 识别草稿的建议类别同步放宽：视觉模型仍只输出原四类，
-- 但表结构不应比正式衣物更严格，避免以后接入新类别时还要再迁一次。
alter table photo_regions
    drop constraint if exists photo_regions_category_known;

alter table photo_regions
    add constraint photo_regions_category_known
    check (suggested_category is null
           or suggested_category in ('top', 'bottom', 'dress', 'shoes',
                                     'outerwear', 'bag', 'accessories'));

commit;
