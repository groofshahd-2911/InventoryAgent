-- Cancellation is simulated. Preserve the purchase order, lines, and request
-- key, including for cancelled drafts. The cumulative SKU cap is not restored.
alter table inventory.purchase_orders
  add column cancelled_on date,
  add column cancellation_reason text,
  add column cancellation_previous_status text,
  add column cancellation_outcome text,
  drop constraint inventory_order_lifecycle_check,
  add constraint inventory_order_lifecycle_check check (
    (
      cancellation_previous_status is null and cancellation_reason is null
      and cancelled_on is null and cancellation_outcome is null
      and (
        (status='draft' and sent_on is null and received_on is null)
        or (status='sent' and sent_on is not null and sent_on>=order_date and received_on is null)
        or (status='received' and sent_on is not null and sent_on>=order_date
            and received_on is not null and received_on>=sent_on)
      )
    )
    or (
      status='cancelled' and received_on is null and cancelled_on is not null
      and cancelled_on>=order_date and cancellation_reason is not null
      and length(cancellation_reason) between 1 and 1000
      and cancellation_previous_status is not null and cancellation_outcome is not null
      and (
        (cancellation_previous_status='draft' and sent_on is null and cancellation_outcome='reservation_released')
        or (cancellation_previous_status='sent' and sent_on is not null and sent_on>=order_date
            and cancelled_on>=sent_on and cancellation_outcome='simulated_refund')
      )
    )
  );

create function public.inventory_cancel_order(p_run_id uuid,p_po_id uuid,p_reason text)
returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  state inventory.demo_state%rowtype;
  po inventory.purchase_orders%rowtype;
  previous_status text;
  outcome text := 'rejected';
  error_reason text;
  released numeric(12,2) := 0;
  refunded numeric(12,2) := 0;
  reason text := btrim(p_reason, E' \t\r\n');
begin
  -- Shared by send, receive, reset, and every order-writing operation.
  select * into state from inventory.demo_state where singleton and run_id=p_run_id for update;
  if not found then
    error_reason := 'Unknown or stale run';
  elsif reason is null or length(reason) not between 1 and 1000 then
    error_reason := 'Cancellation reason must contain 1 to 1000 characters';
  else
    select * into po from inventory.purchase_orders where id=p_po_id and run_id=p_run_id;
    previous_status := po.status;
    if not found then
      error_reason := 'Order not found in the active run';
    elsif po.status='received' then
      error_reason := 'Received orders cannot be cancelled';
    elsif po.status='cancelled' then
      previous_status := po.cancellation_previous_status;
      outcome := 'already_cancelled';
    else
      if po.status='draft' then
        released := po.total;
        outcome := 'reservation_released';
      else
        refunded := po.total;
        outcome := 'simulated_refund';
      end if;
      update inventory.purchase_orders
        set status='cancelled', cancelled_on=state.simulated_date, cancellation_reason=reason,
            cancellation_previous_status=previous_status, cancellation_outcome=outcome
        where id=po.id returning * into po;
      update inventory.demo_state set reserved=reserved-released, spent=spent-refunded
        where singleton returning * into state;
    end if;
  end if;

  return jsonb_build_object(
    'order_id',p_po_id,'previous_status',previous_status,'current_status',po.status,
    'outcome',outcome,'error_reason',error_reason,'cancelled_on',po.cancelled_on,
    'cancellation_reason',po.cancellation_reason,
    'released_amount',released::text,'refunded_amount',refunded::text,
    'budget',case when state.run_id is null then null else jsonb_build_object(
      'available_budget',(state.budget-state.reserved-state.spent)::text,
      'reserved',state.reserved::text,'spent',state.spent::text,'currency',state.currency) end);
end;
$$;

revoke all on function public.inventory_cancel_order(uuid,uuid,text) from public,anon,authenticated;
grant execute on function public.inventory_cancel_order(uuid,uuid,text) to service_role;

create or replace function public.inventory_send_order(p_run_id uuid,p_po_id uuid)
returns uuid language plpgsql security invoker set search_path = '' as $$
declare
  state inventory.demo_state%rowtype;
  po inventory.purchase_orders%rowtype;
begin
  select * into state from inventory.demo_state where singleton and run_id=p_run_id for update;
  if not found then raise exception 'Unknown or stale run'; end if;
  select * into po from inventory.purchase_orders where id=p_po_id and run_id=p_run_id;
  if not found then raise exception 'Unknown purchase order'; end if;
  if po.status='cancelled' then raise exception 'Cancelled orders cannot be sent'; end if;
  if po.status <> 'draft' then return po.id; end if;
  if state.simulated_date >= state.deadline then raise exception 'Delivery deadline exceeded on send'; end if;
  if exists (select 1 from inventory.po_lines where po_id=po.id and state.simulated_date+lead_days>state.deadline) then
    raise exception 'Delivery deadline exceeded on send';
  end if;

  update inventory.po_lines set expected_date=state.simulated_date+lead_days where po_id=po.id;
  update inventory.purchase_orders set status='sent',sent_on=state.simulated_date where id=po.id;
  update inventory.demo_state set reserved=reserved-po.total,spent=spent+po.total where singleton;
  return po.id;
end;
$$;
