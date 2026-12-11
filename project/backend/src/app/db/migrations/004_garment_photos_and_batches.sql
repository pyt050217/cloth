-- 004_garment_photos_and_batches.sql
-- 目的：衣物照片（永久）与识别草稿（24h）的表结构（MVD 1.8 §13 / vision-clothing-architecture.md §4）。
--
-- 设计要点：
--   * 只**新增**表，不修改任何已有表。历史数据（已有 garments）完全不受影响。
--   * 刻意**不加**「每件衣物至少 1 张照片」的约束：历史衣物没有照片行，
--     加了下限会让迁移与读路径失败。该下限只在新创建事务里由应用层保证（MVD D17）。
--   * 全部语句可重复执行（create ... if not exists），与 003 风格一致。
--   * 多用户完整性沿用项目既有口径：父表 unique (user_id, id)，
--     子表用组合外键 (user_id, xxx_id) → 父表 (user_id, id)。
--
-- 清理顺序的不变量（MVD D21）：
--   photo_file_deletions 里的路径必须先于文件删除存在；文件确认删除后才删除该行。
--   因此这里的表结构不提供「级联到队列」的捷径，删除顺序由 CLI 负责。

begin;

-- ---------------------------------------------------------------- 正式衣物照片

create table if not exists garment_photos (
    id                   uuid primary key default gen_random_uuid(),
    user_id              uuid not null references users (id) on delete cascade,
    garment_id           uuid not null,
    photo_path           text not null,
    source_type          text not null
                         check (source_type in ('direct_upload', 'daily_photo_crop')),
    source_batch_id      uuid,
    crop_x               integer,
    crop_y               integer,
    crop_w               integer,
    crop_h               integer,
    width                integer not null check (width > 0),
    height               integer not null check (height > 0),
    byte_size            integer not null check (byte_size > 0),
    sha256               bytea not null,
    position             smallint not null,
    created_at           timestamptz not null default now(),
    constraint garment_photos_path_not_blank check (length(btrim(photo_path)) > 0),
    constraint garment_photos_position_range check (position between 1 and 3),
    -- 裁剪图必须成对带着四个坐标，且短边不小于 128（MVD §13.7）。
    constraint garment_photos_crop_pair check (
        (source_type = 'direct_upload'
            and crop_x is null and crop_y is null
            and crop_w is null and crop_h is null)
        or (
            source_type = 'daily_photo_crop'
            and crop_x is not null and crop_y is not null
            and crop_w is not null and crop_h is not null
            and crop_x >= 0 and crop_y >= 0
            and crop_w >= 128 and crop_h >= 128
        )
    ),
    constraint garment_photos_user_id_id_key unique (user_id, id),
    constraint garment_photos_garment_position_key unique (garment_id, position),
    -- 衣物必须属于同一用户；RESTRICT 与既有子表风格一致（衣物走软删除）。
    constraint garment_photos_user_garment_fkey
        foreign key (user_id, garment_id)
        references garments (user_id, id) on delete restrict
);

create index if not exists garment_photos_user_garment_idx
    on garment_photos (user_id, garment_id);

-- ---------------------------------------------------------------- 识别草稿

create table if not exists photo_batches (
    id           uuid primary key default gen_random_uuid(),
    user_id      uuid not null references users (id) on delete cascade,
    kind         text not null check (kind in ('single_garment', 'daily_photo')),
    status       text not null default 'uploaded'
                 check (status in ('uploaded', 'detected', 'consumed', 'cancelled')),
    created_at   timestamptz not null default now(),
    expires_at   timestamptz not null default now() + interval '24 hours',
    consumed_at  timestamptz,
    constraint photo_batches_user_id_id_key unique (user_id, id)
);

-- 清理任务按 expires_at 扫描；列表按用户与时间。
create index if not exists photo_batches_expires_idx on photo_batches (expires_at);
create index if not exists photo_batches_user_created_idx
    on photo_batches (user_id, created_at);

create table if not exists photo_batch_images (
    id             uuid primary key default gen_random_uuid(),
    user_id        uuid not null references users (id) on delete cascade,
    batch_id       uuid not null,
    original_path  text not null,
    width          integer not null check (width > 0),
    height         integer not null check (height > 0),
    byte_size      integer not null check (byte_size > 0),
    created_at     timestamptz not null default now(),
    constraint photo_batch_images_path_not_blank check (length(btrim(original_path)) > 0),
    constraint photo_batch_images_user_id_id_key unique (user_id, id),
    constraint photo_batch_images_user_batch_fkey
        foreign key (user_id, batch_id)
        references photo_batches (user_id, id) on delete cascade
);

create index if not exists photo_batch_images_user_batch_idx
    on photo_batch_images (user_id, batch_id);

create table if not exists photo_regions (
    id                      uuid primary key default gen_random_uuid(),
    user_id                 uuid not null references users (id) on delete cascade,
    batch_id                uuid not null,
    image_id                uuid not null,
    crop_x                  integer not null,
    crop_y                  integer not null,
    crop_w                  integer not null,
    crop_h                  integer not null,
    suggested_category      text,
    suggested_color         text,
    suggested_style_tags    text[],
    suggested_warmth_level  integer,
    confidence              text,
    crop_path               text,
    created_at              timestamptz not null default now(),
    -- 坐标由服务端校验后写入；短边下限与正式照片一致。
    constraint photo_regions_crop_valid check (
        crop_x >= 0 and crop_y >= 0 and crop_w >= 128 and crop_h >= 128
    ),
    -- 建议品类若存在，必须属于现有四个品类；非法值由 Parser 置 NULL，不落库。
    constraint photo_regions_category_known check (
        suggested_category is null
        or suggested_category in ('top', 'bottom', 'dress', 'shoes')
    ),
    constraint photo_regions_warmth check (
        suggested_warmth_level is null
        or suggested_warmth_level between 1 and 5
    ),
    constraint photo_regions_user_id_id_key unique (user_id, id),
    constraint photo_regions_user_batch_fkey
        foreign key (user_id, batch_id)
        references photo_batches (user_id, id) on delete cascade,
    constraint photo_regions_user_image_fkey
        foreign key (user_id, image_id)
        references photo_batch_images (user_id, id) on delete cascade
);

create index if not exists photo_regions_user_batch_idx
    on photo_regions (user_id, batch_id);

-- ---------------------------------------------------------------- 待删文件队列

-- 为什么单独一张表：数据库行删除后，文件路径不能跟着消失。
-- 若先删批次行再删文件，一旦文件删除失败就永远不知道要删哪个文件
-- （违反 MVD D21「不得先删除数据库追踪再丢失文件清理能力」）。
-- 顺序固定：路径入队 → 删批次行 → 删文件 → 删队列行。
-- 内部队列、不对外暴露，因此用 bigserial 而不是 uuid（项目负责人批准）。

create table if not exists photo_file_deletions (
    id               bigint generated always as identity primary key,
    path             text not null,
    reason           text not null
                     check (reason in ('expired', 'cancelled', 'consumed', 'orphan')),
    attempts         integer not null default 0 check (attempts >= 0),
    last_error       text,
    next_attempt_at  timestamptz not null default now(),
    created_at       timestamptz not null default now(),
    constraint photo_file_deletions_path_not_blank check (length(btrim(path)) > 0),
    -- 同一路径只排一次队，重试由 attempts/next_attempt_at 表达。
    constraint photo_file_deletions_path_key unique (path)
);

create index if not exists photo_file_deletions_due_idx
    on photo_file_deletions (next_attempt_at, id);

commit;
