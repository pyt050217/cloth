-- AI Wardrobe 两天 MVP 建表 DDL（MVD T2.1，审核修订 P0-2 / P1-3）
-- 约束：
--   * 无照片列（R1）；价格以分存储；model_calls / event_logs 无自由文本列（R9）。
--   * 多用户完整性：所有跨表关联同时带 user_id，用组合外键
--     foreign key (user_id, xxx_id) references 父表 (user_id, id)，
--     数据库层面阻止用户 A 的计划/事件关联用户 B 的衣物或地点。
--   * 全部语句可重复执行（create ... if not exists）。
-- 注意：本文件是**初始 Schema 的幂等初始化**，不是数据库迁移工具。
--       未来任何 DDL 变更必须走版本化迁移（见 mvp-decisions.md §11.4）。

create table if not exists users (
    id                uuid primary key default gen_random_uuid(),
    username          text not null,
    username_lower    text generated always as (lower(username)) stored,
    password_hash     bytea not null,
    salt              bytea not null,
    iterations        integer not null check (iterations > 0),
    created_at        timestamptz not null default now(),
    constraint users_username_unique unique (username_lower)
);

create table if not exists sessions (
    id            uuid primary key default gen_random_uuid(),
    user_id       uuid not null references users (id) on delete cascade,
    token_hash    bytea not null unique,
    created_at    timestamptz not null default now(),
    expires_at    timestamptz not null
);

create index if not exists sessions_user_id_idx on sessions (user_id);

create table if not exists locations (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null references users (id) on delete cascade,
    name        text not null,
    city        text,
    latitude    double precision,
    longitude   double precision,
    is_current  boolean not null default false,
    created_at  timestamptz not null default now(),
    deleted_at  timestamptz,
    constraint locations_name_not_blank check (length(btrim(name)) > 0),
    -- 坐标必须成对：要么两者同时为空，要么同时合法。
    -- 不能写成 `(lat is null and lng is null) or (lat between ... and lng between ...)`：
    -- 只有一个为 NULL 时后半段求值为 NULL，而 CHECK 对 NULL 放行，
    -- 会允许「半对坐标」。`is not null` 必须显式前置。
    constraint locations_coordinate_pair_not_half check (
        (latitude is null and longitude is null)
        or (
            latitude is not null
            and longitude is not null
            and latitude between -90 and 90
            and longitude between -180 and 180
        )
    ),
    -- 组合外键的目标键：保证 (user_id, id) 唯一，供子表按用户关联。
    constraint locations_user_id_id_key unique (user_id, id)
);

create index if not exists locations_user_id_idx on locations (user_id);

-- 同一用户至多一个当前地点（切换互斥）。
create unique index if not exists locations_one_current_per_user
    on locations (user_id)
    where is_current and deleted_at is null;

create table if not exists garments (
    id                   uuid primary key default gen_random_uuid(),
    user_id              uuid not null references users (id) on delete cascade,
    location_id          uuid not null,
    name                 text not null,
    category             text not null
                         check (category in ('top', 'bottom', 'dress', 'shoes')),
    wash_status          text not null
                         check (wash_status in ('available', 'needs_wash')),
    wash_state_version   integer not null default 0 check (wash_state_version >= 0),
    confirmation_status  text not null default 'confirmed'
                         check (confirmation_status in ('pending', 'confirmed')),
    ownership_status     text not null default 'active'
                         check (ownership_status in ('active', 'discarded', 'gifted')),
    color                text,
    style_tags           text[],
    warmth_level         integer check (warmth_level between 1 and 5),
    price_cents          bigint check (price_cents >= 0),
    created_at           timestamptz not null default now(),
    deleted_at           timestamptz,
    constraint garments_name_not_blank check (length(btrim(name)) > 0),
    constraint garments_user_id_id_key unique (user_id, id),
    -- 地点必须属于同一用户，不存在「把衣物放进别人的衣橱地点」。
    constraint garments_user_location_fkey
        foreign key (user_id, location_id)
        references locations (user_id, id) on delete restrict
);

create index if not exists garments_user_location_idx
    on garments (user_id, location_id);

create table if not exists outfit_plans (
    id             uuid primary key default gen_random_uuid(),
    user_id        uuid not null references users (id) on delete cascade,
    location_id    uuid not null,
    activity_tag   text not null,
    reason         text,
    created_at     timestamptz not null default now(),
    constraint outfit_plans_user_id_id_key unique (user_id, id),
    constraint outfit_plans_user_location_fkey
        foreign key (user_id, location_id)
        references locations (user_id, id) on delete restrict
);

create index if not exists outfit_plans_user_id_idx on outfit_plans (user_id);

create table if not exists outfit_plan_items (
    user_id      uuid not null,
    plan_id      uuid not null,
    garment_id   uuid not null,
    position     integer not null check (position >= 0),
    primary key (plan_id, garment_id),
    -- 计划与衣物都必须属于同一用户。
    constraint outfit_plan_items_plan_user_fkey
        foreign key (user_id, plan_id)
        references outfit_plans (user_id, id) on delete cascade,
    constraint outfit_plan_items_garment_user_fkey
        foreign key (user_id, garment_id)
        references garments (user_id, id) on delete restrict
);

create table if not exists wear_events (
    id                uuid primary key default gen_random_uuid(),
    user_id           uuid not null references users (id) on delete cascade,
    beijing_date      date not null,
    activity_tag      text,
    status            text not null default 'confirmed'
                      check (status in ('draft', 'confirmed', 'revoked')),
    idempotency_key   text not null,
    created_at        timestamptz not null default now(),
    confirmed_at      timestamptz,
    revoked_at        timestamptz,
    constraint wear_events_idempotency_unique unique (user_id, idempotency_key),
    constraint wear_events_user_id_id_key unique (user_id, id)
);

create index if not exists wear_events_user_date_idx
    on wear_events (user_id, beijing_date, status);

create table if not exists wear_event_items (
    user_id                   uuid not null,
    event_id                  uuid not null,
    garment_id                uuid not null,
    wash_status_before        text not null
                              check (wash_status_before in ('available', 'needs_wash')),
    wash_status_source_event  uuid,
    chain_version_baseline    integer not null check (chain_version_baseline >= 0),
    primary key (event_id, garment_id),
    -- 事件、衣物、来源事件都必须属于同一用户。
    constraint wear_event_items_event_user_fkey
        foreign key (user_id, event_id)
        references wear_events (user_id, id) on delete cascade,
    constraint wear_event_items_garment_user_fkey
        foreign key (user_id, garment_id)
        references garments (user_id, id) on delete restrict,
    -- 来源事件可空；非空时必须是同一用户的真实事件。
    constraint wear_event_items_source_event_user_fkey
        foreign key (user_id, wash_status_source_event)
        references wear_events (user_id, id) on delete restrict
);

create index if not exists wear_event_items_garment_idx
    on wear_event_items (user_id, garment_id);

-- 模型调用日志：只允许计数与枚举，无自由文本列（R9）。
create table if not exists model_calls (
    id                 bigint generated always as identity primary key,
    user_id            uuid references users (id) on delete set null,
    feature            text not null,
    model_name         text not null,
    elapsed_ms         integer not null check (elapsed_ms >= 0),
    ok                 boolean not null,
    error_type         text,
    http_status        integer,
    prompt_tokens      integer check (prompt_tokens >= 0),
    completion_tokens  integer check (completion_tokens >= 0),
    candidate_count    integer check (candidate_count >= 0),
    scene_count        integer check (scene_count >= 0),
    had_weather        boolean not null default false,
    created_at         timestamptz not null default now()
);

create index if not exists model_calls_user_idx on model_calls (user_id, created_at);

create table if not exists event_logs (
    id          bigint generated always as identity primary key,
    request_id  text not null,
    user_id     uuid references users (id) on delete set null,
    action      text not null,
    ok          boolean not null,
    error_type  text,
    elapsed_ms  integer check (elapsed_ms >= 0),
    created_at  timestamptz not null default now()
);

create index if not exists event_logs_user_idx on event_logs (user_id, created_at);

-- 迁移版本播种。
--
-- 为什么需要：本文件建出的结构**已经包含** 001 的全部成果（组合外键与
-- `(user_id, id)` 唯一键），也就是「结构 = 跑完 001 之后」。但 init-db 原本
-- 不写 schema_migrations，于是新库处于「结构领先于版本记录」的状态；再跑
-- migrate 会重放 001，在
--   alter table locations drop constraint locations_user_id_id_key
-- 处撞上子表组合外键对该索引的依赖而失败。
--
-- 在这里播种，等于让 init-db 如实产出「结构已到此版本」的库，
-- 使全新库的初始化路径与已有库的升级路径共享同一份版本事实。
--
-- 维护约定：**新增迁移时，必须同时把版本号加进下面的列表**。
--   tests/test_db_init_and_migrate.py::test_schema_seeds_every_discovered_migration
-- 会在忘记同步时立刻失败。
--
-- `on conflict do nothing` 保证 init-db 可重复执行（已有库不会被改动）。

create table if not exists schema_migrations (
    version     text primary key,
    applied_at  timestamptz not null default now()
);

insert into schema_migrations (version) values
    ('001_multi_user_integrity.sql'),
    ('002_drop_session_expiry_check.sql'),
    ('003_locations_coordinate_pair.sql')
on conflict (version) do nothing;
