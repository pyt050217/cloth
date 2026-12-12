-- 006_daily_outfits_and_wear_unique.sql
-- 目的（第三轮 Daily Outfit / CPW）：
--
-- 1. `outfit_plans` 增加 `plan_date` 与 `plan_slot`：每日穿搭必须能按自然日
--    归属，并能在数据库层保证「同一用户同一天最多 3 套」。原表只有
--    created_at，无法表达日期与名额。
-- 2. 新增 `wear_daily_claims`：同一用户、同一件衣物、同一自然日最多 1 条
--    有效穿着记录。这是 MVD 规则乙的**持久化兜底**——只在「确认穿着」时插入，
--    「撤销」时删除，因此表里存在的行恰好对应有效穿着。
--
-- 为什么用独立表而不是部分唯一索引：
--   * PostgreSQL 的部分索引 predicate 不能引用其它表，无法用
--     `wear_events.status = 'confirmed'` 过滤 `wear_event_items`；
--   * 维护冗余的 `is_confirmed` 列需要额外触发器保持同步，容易漂移；
--   * 独立表的行生命周期与「确认/撤销」完全一致，唯一约束天然只覆盖有效记录。
--
-- 兼容性：
--   * demo / test 库当前 `outfit_plans` 与 `wear_events` 均为空，回填无数据可处理；
--     若历史库存在脏数据（同一天 >3 套），本迁移会**失败回滚**（fail closed），
--     不会静默截断或丢弃计划。
--   * 所有语句尽量可重复执行。

begin;

-- ---------------------------------------------------------------- 计划日期与名额

alter table outfit_plans
    add column if not exists plan_date date;

update outfit_plans
   set plan_date = (created_at at time zone 'Asia/Shanghai')::date
 where plan_date is null;

alter table outfit_plans
    alter column plan_date set default ((now() at time zone 'Asia/Shanghai')::date);

alter table outfit_plans
    alter column plan_date set not null;

-- `plan_slot` 可空：历史/测试插入可以不指定名额，由触发器补一个最小值。
-- 应用层（API）总会显式给出 1–3 的名额；这里只保证「同一天不超过 3 套」。
alter table outfit_plans
    add column if not exists plan_slot smallint;

alter table outfit_plans
    drop constraint if exists outfit_plans_plan_slot_range;
alter table outfit_plans
    add constraint outfit_plans_plan_slot_range
    check (plan_slot between 1 and 3);

create index if not exists outfit_plans_user_date_idx
    on outfit_plans (user_id, plan_date);

-- 触发器：为未指定名额的计划分配当天最小空闲名额，并在满 3 套时拒绝。
-- 这是「每日最多 3 套」的数据库级保证，不依赖前端按钮禁用。
create or replace function assign_daily_plan_slot() returns trigger as $$
declare
    used smallint[];
    candidate smallint;
begin
    -- 锁定该用户当天的计划，串行化并发插入。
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
            raise exception 'daily_plan_limit_reached'
                using errcode = 'check_violation';
        end if;
        new.plan_slot := candidate;
    elsif used @> array[new.plan_slot] then
        raise exception 'daily_plan_slot_taken'
            using errcode = 'unique_violation';
    end if;
    return new;
end;
$$ language plpgsql;

drop trigger if exists outfit_plans_assign_slot on outfit_plans;
create trigger outfit_plans_assign_slot
    before insert or update of user_id, plan_date, plan_slot on outfit_plans
    for each row execute function assign_daily_plan_slot();

-- ---------------------------------------------------------------- 每日穿着唯一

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

commit;
