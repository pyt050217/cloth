-- 008_avatar_schema.sql
-- 阶段：Stage 20B 审批通过后正式移入 db/migrations（2026-12-24）；只在测试库验证，未执行生产迁移。
-- 目的：个人虚拟形象（唯一 avatar + 多历史版本）、私有照片、派生资产与拟合任务表。
--
-- 设计约定（详见 docs/avatar-storage-design.md）：
--   * 只新增表/索引/约束，不修改任何已有业务表的数据结构；旧表与旧数据不受影响。
--   * 多用户完整性沿用项目口径：父表 unique (user_id, id)，子表组合外键 (user_id, xxx_id)。
--   * 一个用户只有一个当前 Avatar 实体（avatars.user_id 唯一）；允许多个历史版本；
--     每个用户至多一个 is_current=true 的版本（部分唯一索引保证）。
--   * 照片（avatar_photos）、三维网格/三视角/写实图（avatar_assets）分别管理、独立生命周期。
--   * 未确认形象不得用于正式试穿：is_current 仅允许 confirmed 且 user_confirmed=true。
--   * 删除照片不误删历史形象：照片软删除 + 独立删除队列；版本引用使用
--     ON DELETE SET NULL (photo_reference_id)（PostgreSQL 15+ 列级 SET NULL）。
--   * photo_file_deletions 仅追加 avatar 照片/资产清理 reason；删除逻辑在 Stage 20C 落地，
--     在代码读取这些 reason 之前，队列中不会出现它们。
--   * 全部语句可重复执行（create ... if not exists / drop constraint if exists ... add）。
--
-- 本迁移只新增表/索引/约束；不修改任何已有行的数据语义。

begin;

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

-- ---------------------------------------------------------------- 07 删除队列 reason 扩展

-- photo_file_deletions 是既有清理队的列表；这里只追加 avatar 照片/资产的 reason。
-- 删除执行代码在 Stage 20C 落地前不会读取这些 reason；现有清理逻辑保持原样。
alter table photo_file_deletions
    drop constraint if exists photo_file_deletions_reason_check;
alter table photo_file_deletions
    drop constraint if exists photo_file_deletions_avatar_path_check;

alter table photo_file_deletions
    add constraint photo_file_deletions_reason_check
    check (reason in (
        'expired', 'cancelled', 'consumed', 'orphan', 'garment_deleted',
        'avatar_photo_deleted', 'avatar_photo_expired', 'avatar_asset_discarded'
    ));

-- 路径与 reason 绑定：avatar 路径只能用 avatar 专用 reason，且照片 reason 只能指向
-- avatars/<user>/photos/，资产 reason 只能指向 avatars/<user>/<avatar>/<ver>/{mesh,views,realistic}/。
-- 普通清理 reason 不得触碰 avatars/ 目录（历史版本网格/三视角/写实图不会被照片清理队列误删）。
alter table photo_file_deletions
    add constraint photo_file_deletions_avatar_path_check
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
    );

commit;
