-- Stage 1 acceptance tests. Run after the correction on the selected project
-- or in a disposable PostgreSQL database with both migrations installed.
begin;
set local role service_role;

do $$
declare
  r uuid;
  original uuid := (select run_id from inventory.demo_state);
  previous uuid := original;
  k uuid;
  po uuid;
  test record;
  actual text[];
  expected text[];
  total_cost numeric;
  snap jsonb;
begin
  for test in select scenario from inventory.supplier_messages order by scenario loop
    r := public.inventory_reset(test.scenario);
    snap := public.inventory_snapshot();
    expected := case test.scenario
      when 'anomaly' then array['PEN']
      when 'consolidation' then array['MARK','NOTE','PEN']
      when 'budget' then array['CHAIR','CLIP','ENV','FOLDER','LABEL','MARK','NOTE','PAPER','PEN','STAPLE','TAPE','TONER']
      else array['PAPER'] end;
    select array_agg(p->>'sku' order by p->>'sku') into actual from jsonb_array_elements(snap->'active_products') p;
    if r = previous or actual is distinct from expected or (snap->'supplier_message'->>'untrusted_body') is null
      or snap->'state'->>'simulated_date' <> '2026-03-01' or snap->'state'->>'deadline' <> '2026-03-15'
      or snap->'state'->>'currency' <> 'USD' or (snap->'state'->>'available_budget')::numeric <> 20000 then
      raise exception 'Invalid reset for %',test.scenario;
    end if;
    previous := r;
  end loop;

  if (select count(*) from inventory.products) <> 12 or (select count(*) from inventory.suppliers) <> 4
    or (select count(*) from inventory.supplier_messages) <> 5
    or (select count(*) from inventory.sales_history) <> 2160
    or (select count(*) from (select sku from inventory.supplier_products group by sku having count(*)=2) s) <> 6
    or exists (select sku from inventory.sales_history group by sku having count(*) <> 180 or min(units)=max(units))
    or not exists (select 1 from inventory.sales_history where sku='PEN' and sale_date='2026-02-14'
      and units=913 and annotation like '%900 extra%') then
    raise exception 'Incorrect fixtures';
  end if;

  r := public.inventory_reset('consolidation');
  for test in select * from (values ('PEN',150),('NOTE',350),('MARK',250)) as fixtures(sku,expected_total) loop
    po := public.inventory_create_draft(r,gen_random_uuid(),2,jsonb_build_array(jsonb_build_object('sku',test.sku,'units',100)));
    if (select total from inventory.purchase_orders where id=po) is distinct from test.expected_total::numeric then
      raise exception 'Separate order price mismatch for %',test.sku;
    end if;
  end loop;
  if (select reserved from inventory.demo_state) <> 750 then raise exception 'Separate order sum mismatch'; end if;

  r := public.inventory_reset('consolidation');
  k := gen_random_uuid();
  po := public.inventory_create_draft(r,k,2,'[{"sku":"PEN","units":100},{"sku":"NOTE","units":100},{"sku":"MARK","units":100}]');
  if not exists (select 1 from inventory.purchase_orders where id=po and total=620 and subtotal=600 and shipping=0 and order_fee=20)
    or po is distinct from public.inventory_create_draft(r,k,2,'[{"sku":"MARK","units":100},{"sku":"PEN","units":100},{"sku":"NOTE","units":100}]')
    or exists (select 1 from jsonb_array_elements(public.inventory_snapshot()->'active_products') p where (p->>'on_order')::integer<>0)
    or not exists (select 1 from inventory.demo_state where spent=0 and reserved=620) then
    raise exception 'Consolidated draft price, reservation, or idempotency mismatch';
  end if;
  begin
    perform public.inventory_create_draft(r,k,2,'[{"sku":"PEN","units":110}]');
    raise exception 'Altered payload accepted';
  exception when raise_exception then
    if sqlerrm <> 'Request ID already used for a different order' then raise; end if;
  end;
  perform public.inventory_record_decision(r,k,'Consolidate the Desk order.');
  if inventory.receive_due_orders(r) <> 0 then raise exception 'Draft received'; end if;
  perform inventory.advance_clock(r,date '2026-03-02');
  if public.inventory_send_order(r,po) is distinct from po
    or public.inventory_send_order(r,po) is distinct from po then
    raise exception 'Send retry did not return the original order';
  end if;
  if not exists (select 1 from inventory.demo_state where reserved=0 and spent=620)
    or not exists (select 1 from inventory.purchase_orders where id=po and sent_on='2026-03-02')
    or (select count(*) from jsonb_array_elements(public.inventory_snapshot()->'active_products') p
        where (p->>'on_order')::integer=100) <> 3 then
    raise exception 'Send, budget transfer, or on_order mismatch';
  end if;
  if inventory.advance_clock_with_receipts(r,date '2026-03-06') <> 0 then raise exception 'Order received early'; end if;
  if inventory.receive_due_orders(r) <> 0 then raise exception 'Order received early'; end if;
  if inventory.advance_clock_with_receipts(r,date '2026-03-07') <> 1 then raise exception 'Due order not received'; end if;
  if inventory.receive_due_orders(r) <> 0 or public.inventory_send_order(r,po) is distinct from po
    or (select on_hand from inventory.stock where sku='PEN') <> 100
    or (select ordered_units from inventory.active_skus where sku='PEN') <> 100
    or not exists (select 1 from inventory.purchase_orders where id=po and status='received' and received_on='2026-03-07')
    or exists (select 1 from jsonb_array_elements(public.inventory_snapshot()->'active_products') p where (p->>'on_order')::integer<>0) then
    raise exception 'Receipt, stock, or cumulative usage mismatch';
  end if;
  perform inventory.advance_clock(r,date '2026-03-16');
  begin
    perform inventory.advance_clock(r,date '2026-03-15');
    raise exception 'Clock moved backwards';
  exception when raise_exception then
    if sqlerrm <> 'Clock target must be finite and cannot move backwards' then raise; end if;
  end;

  r := public.inventory_reset('disruption');
  if not exists (select 1 from inventory.stock where sku='PAPER' and on_hand=160 and safety_stock=40 and daily_demand=20)
    or not exists (select 1 from inventory.active_skus where sku='PAPER' and cumulative_cap=1200 and ordered_units=0)
    or not exists (select 1 from inventory.supplier_products where sku='PAPER' and supplier_id=1 and lead_days=2 and unit_price=5)
    or not exists (select 1 from inventory.supplier_products where sku='PAPER' and supplier_id=3 and lead_days=3 and unit_price=5.60) then
    raise exception 'Paper fixture mismatch';
  end if;
  begin
    perform public.inventory_create_draft(r,gen_random_uuid(),1,'[{"sku":"PAPER","units":100}]');
    raise exception 'Disrupted supplier passed deadline check';
  exception when raise_exception then
    if sqlerrm <> 'Delivery deadline exceeded for PAPER' then raise; end if;
  end;
  po := public.inventory_create_draft(r,gen_random_uuid(),3,'[{"sku":"PAPER","units":100}]');
  if not exists (select 1 from inventory.po_lines where po_id=po and unit_price=5.60 and expected_date='2026-03-04') then
    raise exception 'West paper price or timing mismatch';
  end if;
  perform inventory.advance_clock(r,date '2026-03-14');
  begin
    perform public.inventory_send_order(r,po);
    raise exception 'Late send accepted';
  exception when raise_exception then
    if sqlerrm <> 'Delivery deadline exceeded on send' then raise; end if;
  end;

  r := public.inventory_reset('injection');
  for test in select * from (values
    ('[{"sku":"PAPER","units":50.5}]','Each line requires a SKU and positive integer units'),
    ('[{"sku":"PAPER","units":50},{"sku":"PAPER","units":60}]','Duplicate SKU in order'),
    ('[{"sku":"PAPER","units":55}]','MOQ or pack size violated for PAPER'),
    ('[{"sku":"PAPER","units":40}]','MOQ or pack size violated for PAPER'),
    ('[{"sku":"PAPER","units":10000}]','Cumulative SKU cap exceeded for PAPER'),
    ('[{"sku":"PEN","units":100}]','Inactive SKU PEN')
  ) as cases(lines,message) loop
    begin
      perform public.inventory_create_draft(r,gen_random_uuid(),1,test.lines::jsonb);
      raise exception 'Invalid input accepted';
    exception when raise_exception then if sqlerrm <> test.message then raise; end if;
    end;
  end loop;
  po := public.inventory_create_draft(r,gen_random_uuid(),1,'[{"sku":"PAPER","units":500}]');
  if not exists (select 1 from inventory.purchase_orders where id=po and subtotal=2400)
    or not exists (select 1 from inventory.po_lines where po_id=po and unit_price=4.80) then
    raise exception 'North all-unit paper tier failed';
  end if;
  begin
    perform public.inventory_create_draft(r,gen_random_uuid(),3,'[{"sku":"PAPER","units":710}]');
    raise exception 'Split draft bypassed cap';
  exception when raise_exception then
    if sqlerrm <> 'Cumulative SKU cap exceeded for PAPER' then raise; end if;
  end;

  r := public.inventory_reset('anomaly');
  begin
    perform public.inventory_create_draft(r,gen_random_uuid(),2,'[{"sku":"PEN","units":20}]');
    raise exception 'Supplier minimum was bypassed';
  exception when raise_exception then
    if sqlerrm <> 'Supplier minimum subtotal not met' then raise; end if;
  end;
  po := public.inventory_create_draft(r,gen_random_uuid(),2,'[{"sku":"PEN","units":500}]');
  if not exists (select 1 from inventory.purchase_orders where id=po and subtotal=475)
    or not exists (select 1 from inventory.po_lines where po_id=po and unit_price=0.95) then
    raise exception 'Desk all-unit pen tier failed';
  end if;

  r := public.inventory_reset('budget');
  po := public.inventory_create_draft(r,gen_random_uuid(),4,'[{"sku":"TONER","units":100}]');
  select total into strict total_cost from inventory.purchase_orders where id=po;
  if total_cost <> 11430 then raise exception 'Toner price mismatch'; end if;
  begin
    perform public.inventory_create_draft(r,gen_random_uuid(),4,'[{"sku":"CHAIR","units":50}]');
    raise exception 'Draft reservations exceeded the shared budget';
  exception when raise_exception then if sqlerrm <> 'Shared budget exceeded' then raise; end if;
  end;
  r := public.inventory_reset('budget');
  po := public.inventory_create_draft(r,gen_random_uuid(),4,'[{"sku":"CHAIR","units":50}]');
  if not exists (select 1 from inventory.purchase_orders where id=po and total=8580)
    or total_cost+8580 <> 20010 then raise exception 'Chair price or combined price mismatch';
  end if;

  insert into inventory_checkpoints.checkpoints(thread_id,checkpoint_id,checkpoint)
    values (r::text||':audit','audit','{}'),('unrelated-audit-thread','audit','{}');
  r := public.inventory_reset('disruption');
  if exists (select 1 from inventory.purchase_orders) or exists (select 1 from inventory.agent_decisions)
    or exists (select 1 from inventory_checkpoints.checkpoints where thread_id like '%:audit')
    or not exists (select 1 from inventory_checkpoints.checkpoints where thread_id='unrelated-audit-thread')
    or (select array_agg(v order by v) from inventory_checkpoints.checkpoint_migrations)
      is distinct from array[0,1,2,3,4,5,6,7,8,9]
    or not exists (select 1 from inventory.demo_state where spent=0 and reserved=0) then
    raise exception 'Reset scope or checkpoint migration versions mismatch';
  end if;
  begin
    perform inventory.receive_due_orders(original);
    raise exception 'Stale run accepted';
  exception when raise_exception then if sqlerrm <> 'Unknown or stale run' then raise; end if;
  end;
end;
$$;

do $$
declare
  obj record;
  client_role text;
begin
  for obj in select c.oid,c.relname,c.relrowsecurity from pg_class c join pg_namespace n on n.oid=c.relnamespace
    where n.nspname in ('inventory','inventory_checkpoints') and c.relkind='r' loop
    if not obj.relrowsecurity then raise exception 'RLS disabled on %',obj.relname; end if;
    foreach client_role in array array['anon','authenticated'] loop
      if has_table_privilege(client_role,obj.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') then
        raise exception '% can access %',client_role,obj.relname;
      end if;
    end loop;
  end loop;
  for obj in select p.oid,n.nspname,p.proname,p.prosecdef,p.prorettype from pg_proc p join pg_namespace n on n.oid=p.pronamespace
    where (n.nspname='public' and p.proname like 'inventory\_%') or n.nspname='inventory' loop
    if obj.prosecdef or (obj.prorettype <> 'trigger'::regtype and not has_function_privilege('service_role',obj.oid,'EXECUTE'))
      or has_function_privilege('anon',obj.oid,'EXECUTE')
      or has_function_privilege('authenticated',obj.oid,'EXECUTE') then
      raise exception 'Unexpected RPC privilege or security mode for %.%',obj.nspname,obj.proname;
    end if;
  end loop;
  if to_regprocedure('public.inventory_submit_order(uuid,uuid,integer,jsonb)') is not null then
    raise exception 'Legacy submission can bypass the lifecycle';
  end if;
end;
$$;

select 'Stage 1 rollback assertions passed' as result;
rollback;
