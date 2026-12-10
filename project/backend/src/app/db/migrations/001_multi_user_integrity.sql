-- 001_multi_user_integrity.sql
-- 目的：把 T2.1 初版 Schema 升级为「多用户关联完整性」版本（审核 P0-2 / P1-3）。
-- 原则：不删表、不删数据；只加列（必要时从父表回填）、加唯一约束、替换外键。
-- 可重复执行：每个对象都先 drop ... if exists 再创建。

begin;

-- 1) 父表补 (user_id, id) 唯一键，作为组合外键的目标键。
alter table locations drop constraint if exists locations_user_id_id_key;
alter table locations add constraint locations_user_id_id_key unique (user_id, id);

alter table garments drop constraint if exists garments_user_id_id_key;
alter table garments add constraint garments_user_id_id_key unique (user_id, id);

alter table outfit_plans drop constraint if exists outfit_plans_user_id_id_key;
alter table outfit_plans add constraint outfit_plans_user_id_id_key unique (user_id, id);

alter table wear_events drop constraint if exists wear_events_user_id_id_key;
alter table wear_events add constraint wear_events_user_id_id_key unique (user_id, id);

-- 2) 明细表补 user_id 并从父表回填（空表时回填 0 行，有数据时也安全）。
alter table outfit_plan_items add column if not exists user_id uuid;
update outfit_plan_items i
   set user_id = p.user_id
  from outfit_plans p
 where p.id = i.plan_id
   and i.user_id is null;
alter table outfit_plan_items alter column user_id set not null;

alter table wear_event_items add column if not exists user_id uuid;
update wear_event_items i
   set user_id = e.user_id
  from wear_events e
 where e.id = i.event_id
   and i.user_id is null;
alter table wear_event_items alter column user_id set not null;

-- 3) 用组合外键替换单一外键。
alter table garments drop constraint if exists garments_location_id_fkey;
alter table garments drop constraint if exists garments_user_location_fkey;
alter table garments
    add constraint garments_user_location_fkey
    foreign key (user_id, location_id)
    references locations (user_id, id) on delete restrict;

alter table outfit_plans drop constraint if exists outfit_plans_location_id_fkey;
alter table outfit_plans drop constraint if exists outfit_plans_user_location_fkey;
alter table outfit_plans
    add constraint outfit_plans_user_location_fkey
    foreign key (user_id, location_id)
    references locations (user_id, id) on delete restrict;

alter table outfit_plan_items drop constraint if exists outfit_plan_items_plan_id_fkey;
alter table outfit_plan_items drop constraint if exists outfit_plan_items_garment_id_fkey;
alter table outfit_plan_items drop constraint if exists outfit_plan_items_plan_user_fkey;
alter table outfit_plan_items drop constraint if exists outfit_plan_items_garment_user_fkey;
alter table outfit_plan_items
    add constraint outfit_plan_items_plan_user_fkey
    foreign key (user_id, plan_id)
    references outfit_plans (user_id, id) on delete cascade;
alter table outfit_plan_items
    add constraint outfit_plan_items_garment_user_fkey
    foreign key (user_id, garment_id)
    references garments (user_id, id) on delete restrict;

alter table wear_event_items drop constraint if exists wear_event_items_event_id_fkey;
alter table wear_event_items drop constraint if exists wear_event_items_garment_id_fkey;
alter table wear_event_items drop constraint if exists wear_event_items_event_user_fkey;
alter table wear_event_items drop constraint if exists wear_event_items_garment_user_fkey;
alter table wear_event_items
    add constraint wear_event_items_event_user_fkey
    foreign key (user_id, event_id)
    references wear_events (user_id, id) on delete cascade;
alter table wear_event_items
    add constraint wear_event_items_garment_user_fkey
    foreign key (user_id, garment_id)
    references garments (user_id, id) on delete restrict;

-- 4) P1-3：来源事件外键（同一用户、ON DELETE RESTRICT）。
--    这不构成循环外键：wear_event_items 有两个列各自引用 wear_events，属正常多引用。
alter table wear_event_items
    drop constraint if exists wear_event_items_source_event_user_fkey;
alter table wear_event_items
    add constraint wear_event_items_source_event_user_fkey
    foreign key (user_id, wash_status_source_event)
    references wear_events (user_id, id) on delete restrict;

-- 5) 明细表索引带上 user_id。
drop index if exists wear_event_items_garment_idx;
create index if not exists wear_event_items_garment_idx
    on wear_event_items (user_id, garment_id);

commit;
