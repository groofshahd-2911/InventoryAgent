-- Seed rows have no recorded unmet demand. Clock-generated rows record it,
-- including zero. The existing fixture-scoped reset removes both kinds of
-- demo rows and recreates the original seed rows with this column NULL.
alter table inventory.sales_history
  add column unmet_units integer check (unmet_units >= 0);

comment on column inventory.sales_history.unmet_units is
  'Simulated demand not fulfilled by stock. NULL for historical seed rows.';

create function inventory.advance_clock_with_receipts(p_run_id uuid,p_target date)
returns integer language plpgsql security invoker set search_path = '' as $$
declare
  sale_day date;
  receipts integer := 0;
  product_count bigint;
  rows_written bigint;
begin
  -- Order writes, receipts, and reset take the same scenario-state lock.
  select simulated_date into sale_day from inventory.demo_state
    where singleton and run_id=p_run_id for update;
  if not found then raise exception 'Unknown or stale run'; end if;
  if p_target is null or not isfinite(p_target) or p_target < sale_day then
    raise exception 'Clock target must be finite and cannot move backwards';
  end if;

  select count(*) into product_count from inventory.products;
  while sale_day < p_target loop
    receipts := receipts + inventory.receive_due_orders(p_run_id);

    with demand as (
      select s.sku, s.on_hand, case
        -- Monday through Sunday, from the forward-sales acceptance fixture.
        when s.sku='PAPER' then
          (array[22,20,20,22,24,12,20])[extract(isodow from sale_day)::integer]
        -- Preserve the historical base, weekday multiplier, and jitter phase.
        -- Normalize modulo for dates after the seed's March 1 anchor.
        else b.base_units * case when extract(isodow from sale_day)>=6 then 1 else 2 end
          + mod(mod(date '2026-03-01'-sale_day+b.base_units,5)+5,5)
        end as units
      from inventory.stock s
      join (values ('PAPER',20),('PEN',9),('NOTE',12),('MARK',7),('FOLDER',14),('CLIP',8),
                   ('TAPE',10),('STAPLE',12),('ENV',18),('LABEL',15),('TONER',3),('CHAIR',1))
           as b(sku,base_units) on s.sku=b.sku
    ), sold as (
      update inventory.stock s set on_hand=s.on_hand-least(d.on_hand,d.units)
      from demand d where s.sku=d.sku
      returning s.sku, least(d.on_hand,d.units) as units, greatest(d.units-d.on_hand,0) as unmet_units
    )
    insert into inventory.sales_history (sku,sale_date,units,unmet_units)
    select sku,sale_day,units,unmet_units from sold;

    get diagnostics rows_written = row_count;
    if rows_written <> product_count then
      raise exception 'A product is missing stock or configured simulated demand';
    end if;
    sale_day := sale_day + 1;
    update inventory.demo_state set simulated_date=sale_day where singleton;
  end loop;

  -- Destination-day deliveries are available now. Its sales happen on the
  -- next advance. Retrying the same target only checks for pending receipts.
  return receipts + inventory.receive_due_orders(p_run_id);
end;
$$;

create or replace function inventory.advance_clock(p_run_id uuid,p_target date)
returns date language plpgsql security invoker set search_path = '' as $$
begin
  perform inventory.advance_clock_with_receipts(p_run_id,p_target);
  return p_target;
end;
$$;

revoke all on function inventory.advance_clock_with_receipts(uuid,date) from public,anon,authenticated;
grant execute on function inventory.advance_clock_with_receipts(uuid,date) to service_role;
