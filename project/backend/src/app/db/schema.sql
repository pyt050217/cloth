-- AI Wardrobe 两天 MVP 建表 DDL（MVD T2.1）
-- 约束：无照片列（R1）；价格以分存储；model_calls 无自由文本列（R9）。
-- 全部语句可重复执行（create ... if not exists）。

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
    expires_at    timestamptz not null,
    constraint sessions_expiry_after_creation check (expires_at > created_at)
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
    constraint locations_coordinate_pair check (
        (latitude is null and longitude is null)
        or (latitude between -90 and 90 and longitude between -180 and 180)
    ),
    constraint locations_name_not_blank check (length(btrim(name)) > 0)
);

create index if not exists locations_user_id_idx on locations (user_id);

-- 同一用户至多一个当前地点（切换互斥）。
create unique index if not exists locations_one_current_per_user
    on locations (user_id)
    where is_current and deleted_at is null;

create table if not exists garments (
    id                   uuid primary key default gen_random_uuid(),
    user_id              uuid not null references users (id) on delete cascade,
    location_id          uuid not null references locations (id) on delete restrict,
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
    constraint garments_name_not_blank check (length(btrim(name)) > 0)
);

create index if not exists garments_user_location_idx
    on garments (user_id, location_id);

create table if not exists outfit_plans (
    id             uuid primary key default gen_random_uuid(),
    user_id        uuid not null references users (id) on delete cascade,
    location_id    uuid not null references locations (id) on delete restrict,
    activity_tag   text not null,
    reason         text,
    created_at     timestamptz not null default now()
);

create index if not exists outfit_plans_user_id_idx on outfit_plans (user_id);

create table if not exists outfit_plan_items (
    plan_id      uuid not null references outfit_plans (id) on delete cascade,
    garment_id   uuid not null references garments (id) on delete restrict,
    position     integer not null check (position >= 0),
    primary key (plan_id, garment_id)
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
    constraint wear_events_idempotency_unique unique (user_id, idempotency_key)
);

create index if not exists wear_events_user_date_idx
    on wear_events (user_id, beijing_date, status);

create table if not exists wear_event_items (
    event_id                 uuid not null references wear_events (id) on delete cascade,
    garment_id               uuid not null references garments (id) on delete restrict,
    wash_status_before       text not null
                             check (wash_status_before in ('available', 'needs_wash')),
    wash_status_source_event uuid,
    chain_version_baseline   integer not null check (chain_version_baseline >= 0),
    primary key (event_id, garment_id)
);

create index if not exists wear_event_items_garment_idx
    on wear_event_items (garment_id);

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
