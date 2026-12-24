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
                         check (category in ('top', 'bottom', 'dress', 'shoes',
                                             'outerwear', 'bag', 'accessories')),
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
    plan_date      date not null
                   default ((now() at time zone 'Asia/Shanghai')::date),
    plan_slot      smallint check (plan_slot between 1 and 3),
    created_at     timestamptz not null default now(),
    constraint outfit_plans_user_id_id_key unique (user_id, id),
    constraint outfit_plans_user_location_fkey
        foreign key (user_id, location_id)
        references locations (user_id, id) on delete restrict
);

create index if not exists outfit_plans_user_id_idx on outfit_plans (user_id);
create index if not exists outfit_plans_user_date_idx
    on outfit_plans (user_id, plan_date);

-- 每日最多 3 套计划：触发器分配名额并在满额时拒绝（不依赖前端）。
create or replace function assign_daily_plan_slot() returns trigger as $$
declare
    used smallint[];
    candidate smallint;
begin
    perform pg_advisory_xact_lock(
        hashtextextended('ai-wardrobe:plan-day:' || new.user_id::text
                         || ':' || new.plan_date::text, 0)
    );
    select array_agg(plan_slot) into used
      from outfit_plans
     where user_id = new.user_id
       and plan_date = new.plan_date
       and id is distinct from new.id
       and plan_slot is not null;
    if new.plan_slot is null then
        candidate := 1;
        while candidate <= 3 and used @> array[candidate] loop
            candidate := candidate + 1;
        end loop;
        if candidate > 3 then
            raise exception 'daily_plan_limit_reached' using errcode = 'check_violation';
        end if;
        new.plan_slot := candidate;
    elsif used @> array[new.plan_slot] then
        raise exception 'daily_plan_slot_taken' using errcode = 'unique_violation';
    end if;
    return new;
end;
$$ language plpgsql;

drop trigger if exists outfit_plans_assign_slot on outfit_plans;
create trigger outfit_plans_assign_slot
    before insert or update of user_id, plan_date, plan_slot on outfit_plans
    for each row execute function assign_daily_plan_slot();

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

-- 每日穿着唯一性兜底（MVD 规则乙）：每个 (user, garment, date) 最多一行。
-- 只在「确认穿着」时插入、「撤销」时删除，因此行集合恰好等于有效穿着。
create table if not exists wear_daily_claims (
    user_id       uuid not null references users (id) on delete cascade,
    garment_id    uuid not null,
    beijing_date  date not null,
    event_id      uuid not null,
    created_at    timestamptz not null default now(),
    primary key (user_id, garment_id, beijing_date),
    constraint wear_daily_claims_event_fkey
        foreign key (user_id, event_id)
        references wear_events (user_id, id) on delete cascade,
    constraint wear_daily_claims_garment_fkey
        foreign key (user_id, garment_id)
        references garments (user_id, id) on delete cascade
);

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

-- ---------------------------------------------------------------- 衣物照片与识别草稿
-- 与对应的版本化迁移保持一致（版本号只由 discover_migrations() 决定，
-- 本文件不出现版本字面量）；已有库由 migrate 补齐。
-- 这里同样**不**加「每件衣物至少 1 张」的约束（MVD D17：历史衣物兼容）。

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
    -- 建议品类若存在，必须属于合法品类；非法值由 Parser 置 NULL，不落库。
    -- 视觉模型目前只输出原四类，这里放宽是为与正式衣物表保持一致。
    constraint photo_regions_category_known check (
        suggested_category is null
        or suggested_category in ('top', 'bottom', 'dress', 'shoes',
                                  'outerwear', 'bag', 'accessories')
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
                     check (reason in ('expired', 'cancelled', 'consumed', 'orphan',
                                       'garment_deleted', 'avatar_photo_deleted',
                                       'avatar_photo_expired', 'avatar_asset_discarded')),
    attempts         integer not null default 0 check (attempts >= 0),
    last_error       text,
    next_attempt_at  timestamptz not null default now(),
    created_at       timestamptz not null default now(),
    constraint photo_file_deletions_path_not_blank check (length(btrim(path)) > 0),
    -- 同一路径只排一次队，重试由 attempts/next_attempt_at 表达。
    constraint photo_file_deletions_path_key unique (path),
    -- avatar 路径与 reason 绑定：照片清理 reason 只能指向 avatars/<user>/photos/，
    -- 资产清理 reason 只能指向废弃版本资产；普通 reason 不得触碰 avatars/。
    constraint photo_file_deletions_avatar_path_check
    check (
        (
            path like 'avatars/%'
            and (
                (
                    reason in ('avatar_photo_deleted', 'avatar_photo_expired')
                    and path ~ '^avatars/[0-9a-f-]{36}/photos/[A-Za-z0-9_-][A-Za-z0-9._-]*$'
                )
                or (
                    reason = 'avatar_asset_discarded'
                    and path ~ '^avatars/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9]+/(mesh|views|realistic)/[A-Za-z0-9_-][A-Za-z0-9._-]*$'
                )
            )
        )
        or (
            path not like 'avatars/%'
            and reason in ('expired', 'cancelled', 'consumed', 'orphan', 'garment_deleted')
        )
    )
);

create index if not exists photo_file_deletions_due_idx
    on photo_file_deletions (next_attempt_at, id);

-- ---------------------------------------------------------------- 个人形象（迁移 008）

-- ---------------------------------------------------------------- 01 唯一 Avatar 实体

create table if not exists avatars (
    id          uuid primary key default gen_random_uuid(),
    user_id     uuid not null references users (id) on delete cascade,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now(),
    constraint avatars_user_id_key unique (user_id),
    constraint avatars_user_id_id_key unique (user_id, id)
);

-- ---------------------------------------------------------------- 03 私有照片

create table if not exists avatar_photos (
    id                     uuid primary key default gen_random_uuid(),
    user_id                uuid not null references users (id) on delete cascade,
    photo_kind             text not null,
    photo_path             text not null,
    mime_type              text not null,
    width                  integer not null,
    height                 integer not null,
    byte_size              integer not null,
    sha256                 bytea not null,
    quality_report         jsonb not null default '{}'::jsonb,
    consent_third_party_ai boolean not null default false,
    consent_text_version   text,
    consent_text_sha256    bytea,
    consent_recorded_at    timestamptz,
    deleted_at             timestamptz,
    created_at             timestamptz not null default now(),

    constraint avatar_photos_kind_known check (
        photo_kind in ('face', 'front_full_body', 'side_full_body', 'back_full_body')
    ),
    constraint avatar_photos_path_not_blank check (length(btrim(photo_path)) > 0),
    -- 只允许 avatars/<user_id>/photos/<file>；禁止 garments/、staging/、绝对路径与 ..。
    constraint avatar_photos_path_prefix check (
        photo_path ~ '^avatars/[0-9a-f-]{36}/photos/[A-Za-z0-9_-][A-Za-z0-9._-]*$'
    ),
    constraint avatar_photos_mime_known check (
        mime_type in ('image/jpeg', 'image/png', 'image/webp')
    ),
    constraint avatar_photos_dimensions_positive check (width > 0 and height > 0),
    constraint avatar_photos_byte_size_positive check (byte_size > 0),
    constraint avatar_photos_sha256_length check (octet_length(sha256) = 32),
    constraint avatar_photos_quality_report_object
        check (jsonb_typeof(quality_report) = 'object'),
    -- 授权三字段成对：false 时不得有版本/时间；true 时必须齐全。
    constraint avatar_photos_consent_consistent check (
        (consent_third_party_ai = false
            and consent_text_version is null
            and consent_text_sha256 is null
            and consent_recorded_at is null)
        or (consent_third_party_ai = true
            and consent_text_version is not null
            and length(btrim(consent_text_version)) > 0
            and consent_text_sha256 is not null
            and octet_length(consent_text_sha256) = 32
            and consent_recorded_at is not null)
    ),
    constraint avatar_photos_user_id_id_key unique (user_id, id)
);

create index if not exists avatar_photos_user_created_idx
    on avatar_photos (user_id, created_at desc);
create index if not exists avatar_photos_user_kind_idx
    on avatar_photos (user_id, photo_kind);
-- 同一用户重复上传同一内容（可选去重；不阻止不同格式/裁剪后重新编码的微差）。
create index if not exists avatar_photos_user_sha_idx
    on avatar_photos (user_id, sha256);

-- ---------------------------------------------------------------- 02 Avatar 版本

create table if not exists avatar_versions (
    id                    uuid primary key default gen_random_uuid(),
    user_id               uuid not null references users (id) on delete cascade,
    avatar_id             uuid not null,
    version_no            integer not null,
    status                text not null default 'draft',
    is_current            boolean not null default false,
    user_confirmed        boolean not null default false,
    model_version         text not null,
    calibration_version   text not null,
    user_inputs           jsonb not null,
    parameter_sources     jsonb not null default '{}'::jsonb,
    fitted_dimensions_cm  jsonb not null default '{}'::jsonb,
    fitting_errors_cm     jsonb not null default '{}'::jsonb,
    measurement_caliber   jsonb not null default '{}'::jsonb,
    anny_parameters       jsonb,
    appearance_config     jsonb not null default '{}'::jsonb,
    photo_reference_id    uuid,
    standard_views        jsonb not null default '{}'::jsonb,
    confirmed_at          timestamptz,
    superseded_at         timestamptz,
    created_at            timestamptz not null default now(),
    updated_at            timestamptz not null default now(),

    constraint avatar_versions_version_no_positive check (version_no > 0),
    constraint avatar_versions_status_known check (
        status in ('draft', 'fitting', 'fit_failed', 'fit_ready',
                   'confirmed', 'superseded', 'discarded')
    ),
    constraint avatar_versions_model_version_not_blank
        check (length(btrim(model_version)) > 0),
    constraint avatar_versions_calibration_version_not_blank
        check (length(btrim(calibration_version)) > 0),
    constraint avatar_versions_user_inputs_object
        check (jsonb_typeof(user_inputs) = 'object'),
    constraint avatar_versions_parameter_sources_object
        check (jsonb_typeof(parameter_sources) = 'object'),
    constraint avatar_versions_fitted_dimensions_object
        check (jsonb_typeof(fitted_dimensions_cm) = 'object'),
    constraint avatar_versions_fitting_errors_object
        check (jsonb_typeof(fitting_errors_cm) = 'object'),
    constraint avatar_versions_measurement_caliber_object
        check (jsonb_typeof(measurement_caliber) = 'object'),
    constraint avatar_versions_appearance_object
        check (jsonb_typeof(appearance_config) = 'object'),
    constraint avatar_versions_standard_views_object
        check (jsonb_typeof(standard_views) = 'object'),
    constraint avatar_versions_anny_parameters_object_or_null
        check (anny_parameters is null or jsonb_typeof(anny_parameters) = 'object'),

    -- 只有已确认的版本才可能成为当前版本；当前版本必须 user_confirmed=true。
    constraint avatar_versions_current_requires_confirmed
        check (not is_current or (status = 'confirmed' and user_confirmed)),
    -- 未确认的草稿/拟合中/失败/未确认完成状态不得把 user_confirmed 置为 true。
    constraint avatar_versions_confirmed_states
        check (
            (status in ('confirmed', 'superseded') and user_confirmed)
            or (status not in ('confirmed', 'superseded') and not user_confirmed)
        ),
    -- 已确认版本必须有确认时间；未确认版本不得有确认时间。
    constraint avatar_versions_confirmed_at_consistent
        check (
            (status in ('confirmed', 'superseded') and confirmed_at is not null)
            or (status not in ('confirmed', 'superseded') and confirmed_at is null)
        ),
    -- superseded 必须有退役时间；非 superseded 不得有退役时间。
    constraint avatar_versions_superseded_at_consistent
        check (
            (status = 'superseded' and superseded_at is not null)
            or (status <> 'superseded' and superseded_at is null)
        ),
    -- 当前版本不能是 superseded。
    constraint avatar_versions_current_not_superseded
        check (not (is_current and status = 'superseded')),

    constraint avatar_versions_user_id_id_key unique (user_id, id),
    constraint avatar_versions_avatar_version_key unique (avatar_id, version_no),
    constraint avatar_versions_user_avatar_fkey
        foreign key (user_id, avatar_id)
        references avatars (user_id, id) on delete cascade,
    -- 删除照片（硬删除）仅清空引用，不删除版本。
    constraint avatar_versions_photo_reference_fkey
        foreign key (user_id, photo_reference_id)
        references avatar_photos (user_id, id)
        on delete set null (photo_reference_id)
);

-- 每个用户至多一个当前版本；以及每个 avatar 至多一个当前版本（双保险）。
create unique index if not exists avatar_versions_one_current_per_user_idx
    on avatar_versions (user_id) where is_current;
create unique index if not exists avatar_versions_one_current_per_avatar_idx
    on avatar_versions (avatar_id) where is_current;

create index if not exists avatar_versions_user_created_idx
    on avatar_versions (user_id, created_at desc);
create index if not exists avatar_versions_avatar_version_idx
    on avatar_versions (avatar_id, version_no desc);
create index if not exists avatar_versions_in_progress_idx
    on avatar_versions (user_id, updated_at desc)
    where status in ('fitting', 'fit_ready');

-- ---------------------------------------------------------------- 04 版本 ↔ 来源照片

create table if not exists avatar_version_photos (
    id                 uuid primary key default gen_random_uuid(),
    user_id            uuid not null references users (id) on delete cascade,
    avatar_version_id  uuid not null,
    photo_id           uuid not null,
    role               text not null,
    created_at         timestamptz not null default now(),

    constraint avatar_version_photos_role_known check (
        role in ('face', 'front_full_body', 'side_full_body', 'back_full_body', 'extra')
    ),
    constraint avatar_version_photos_user_id_id_key unique (user_id, id),
    constraint avatar_version_photos_version_photo_key unique (avatar_version_id, photo_id),
    constraint avatar_version_photos_user_version_fkey
        foreign key (user_id, avatar_version_id)
        references avatar_versions (user_id, id) on delete cascade,
    -- 正常删除照片是软删除（deleted_at），不会触发本外键；硬删除仅在没有版本引用时允许。
    -- 用 NO ACTION 而不是 RESTRICT：同一语句里删除用户时，版本级联会先清掉本表行，
    -- NO ACTION 在语句末尾检查因而通过；单独硬删被引用的照片则仍被拒绝。
    constraint avatar_version_photos_user_photo_fkey
        foreign key (user_id, photo_id)
        references avatar_photos (user_id, id) on delete no action
);

-- 每个版本每个具名角色至多一张；extra 允许额外多张。
create unique index if not exists avatar_version_photos_named_role_idx
    on avatar_version_photos (avatar_version_id, role) where role <> 'extra';
create index if not exists avatar_version_photos_user_version_idx
    on avatar_version_photos (user_id, avatar_version_id);
create index if not exists avatar_version_photos_user_photo_idx
    on avatar_version_photos (user_id, photo_id);

-- ---------------------------------------------------------------- 05 派生资产（网格/三视角/写实图）

create table if not exists avatar_assets (
    id                 uuid primary key default gen_random_uuid(),
    user_id            uuid not null references users (id) on delete cascade,
    avatar_version_id  uuid not null,
    asset_kind         text not null,
    storage_path       text not null,
    mime_type          text not null,
    width              integer,
    height             integer,
    byte_size          integer not null,
    sha256             bytea not null,
    view_evidence      text,
    model_version      text,
    prompt_version     text,
    deleted_at         timestamptz,
    created_at         timestamptz not null default now(),

    constraint avatar_assets_kind_known check (
        asset_kind in (
            'mesh_glb', 'mesh_obj',
            'standard_view_front', 'standard_view_side',
            'standard_view_back', 'standard_view_quarter',
            'realistic_standard_image'
        )
    ),
    constraint avatar_assets_storage_path_prefix check (
        storage_path ~ '^avatars/[0-9a-f-]{36}/[0-9a-f-]{36}/[0-9]+/(mesh|views|realistic)/[A-Za-z0-9_-][A-Za-z0-9._-]*$'
    ),
    constraint avatar_assets_mime_not_blank check (length(btrim(mime_type)) > 0),
    constraint avatar_assets_dimensions_pair check (
        (width is null and height is null) or (width > 0 and height > 0)
    ),
    constraint avatar_assets_byte_size_positive check (byte_size > 0),
    constraint avatar_assets_sha256_length check (octet_length(sha256) = 32),
    constraint avatar_assets_view_evidence_known check (
        view_evidence is null
        or view_evidence in ('photo_observed', 'inferred', 'generated')
    ),
    constraint avatar_assets_user_id_id_key unique (user_id, id),
    constraint avatar_assets_user_version_fkey
        foreign key (user_id, avatar_version_id)
        references avatar_versions (user_id, id) on delete cascade
);

-- 同一版本每种资产当前至多一条；软删除后允许重新生成/登记。
create unique index if not exists avatar_assets_active_version_kind_idx
    on avatar_assets (avatar_version_id, asset_kind) where deleted_at is null;
create index if not exists avatar_assets_user_version_idx
    on avatar_assets (user_id, avatar_version_id);
create index if not exists avatar_assets_version_kind_idx
    on avatar_assets (avatar_version_id, asset_kind);

-- ---------------------------------------------------------------- 06 拟合任务队列

create table if not exists avatar_fit_jobs (
    id                   uuid primary key default gen_random_uuid(),
    user_id              uuid not null references users (id) on delete cascade,
    avatar_version_id    uuid not null,
    idempotency_key      text not null,
    status               text not null default 'queued',
    input_payload        jsonb not null,
    result_summary       jsonb not null default '{}'::jsonb,
    error_code           text,
    attempts             integer not null default 0,
    worker_id            text,
    model_version        text not null,
    calibration_version  text not null,
    created_at           timestamptz not null default now(),
    started_at           timestamptz,
    heartbeat_at         timestamptz,
    finished_at          timestamptz,

    constraint avatar_fit_jobs_idempotency_key_not_blank
        check (length(btrim(idempotency_key)) > 0),
    constraint avatar_fit_jobs_status_known check (
        status in ('queued', 'running', 'succeeded', 'failed', 'cancelled')
    ),
    constraint avatar_fit_jobs_input_object
        check (jsonb_typeof(input_payload) = 'object'),
    constraint avatar_fit_jobs_result_object
        check (jsonb_typeof(result_summary) = 'object'),
    constraint avatar_fit_jobs_attempts_non_negative check (attempts >= 0),
    constraint avatar_fit_jobs_model_version_not_blank
        check (length(btrim(model_version)) > 0),
    constraint avatar_fit_jobs_calibration_version_not_blank
        check (length(btrim(calibration_version)) > 0),
    constraint avatar_fit_jobs_status_times check (
        (status = 'queued'
            and started_at is null
            and finished_at is null)
        or (status = 'running'
            and started_at is not null
            and finished_at is null)
        or (status in ('succeeded', 'failed', 'cancelled')
            and started_at is not null
            and finished_at is not null
            and finished_at >= started_at)
    ),
    constraint avatar_fit_jobs_error_code_consistent check (
        (status = 'failed' and error_code is not null
            and length(btrim(error_code)) > 0)
        or (status <> 'failed' and error_code is null)
    ),
    constraint avatar_fit_jobs_user_id_id_key unique (user_id, id),
    constraint avatar_fit_jobs_idempotency_key unique (user_id, idempotency_key),
    constraint avatar_fit_jobs_user_version_fkey
        foreign key (user_id, avatar_version_id)
        references avatar_versions (user_id, id) on delete cascade
);

-- worker 领取：按创建时间取 queued 任务（配合 for update skip locked）。
create index if not exists avatar_fit_jobs_queue_idx
    on avatar_fit_jobs (created_at, id) where status = 'queued';
-- 超时回收：running 心跳早于阈值。
create index if not exists avatar_fit_jobs_running_idx
    on avatar_fit_jobs (heartbeat_at) where status = 'running';
create index if not exists avatar_fit_jobs_user_created_idx
    on avatar_fit_jobs (user_id, created_at desc);
create index if not exists avatar_fit_jobs_version_idx
    on avatar_fit_jobs (avatar_version_id);

-- 簿记表：迁移版本记录。**不在这里播种版本**。
--
-- 为什么不能播种：本文件建出的结构已经包含 001/002/003 的全部成果，但
-- 「结构长这样」并不等于「这些迁移都在这个库上执行过」。无条件写入全部
-- 版本会造成两类事故：
--   1. 已到 002 的库执行 init-db，会把它从未执行过的 003 标记为已应用，
--      而库里根本没有 003 的约束，且 migrate 之后再也不会补上。
--   2. 有业务表但没有版本记录的库执行 init-db，会被静默当成全新库。
--
-- baseline（记录版本）改由 `app.db.schema.apply_schema` 在 Python 里做，
-- 且只在「库是空的」或「版本记录恰好是当前迁移列表的前缀」时执行；
-- 其余情况一律抛 `MigrationStateError` 拒绝。详见该函数的文档。

create table if not exists schema_migrations (
    version     text primary key,
    applied_at  timestamptz not null default now()
);
