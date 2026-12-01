"""Urgency-first, pack-aware planning from one immutable scenario snapshot."""

from collections import defaultdict
from datetime import timedelta

from .calculations import ZERO, basket_price, decimal, first_stockout, money, scheduled_receipts
from .service import DEMAND_WINDOW, _date, _demand, _quote


def _need(today, deadline, arrival, product, demand, receipts):
    """Cover the largest projected safety-stock deficit on or after arrival."""
    balance = product["on_hand"] * DEMAND_WINDOW
    shortage = 0
    safety = product["safety_stock"] * DEMAND_WINDOW
    for offset in range((deadline - today).days + 1):
        day = today + timedelta(days=offset)
        balance += receipts.get(day, 0) * DEMAND_WINDOW - demand
        if day >= arrival:
            shortage = max(shortage, safety - balance)
    return (shortage + DEMAND_WINDOW - 1) // DEMAND_WINDOW


def plan(snapshot, overrides):
    state = snapshot["state"]
    today, deadline = _date(state["simulated_date"]), _date(state["deadline"])
    budget = decimal(state["available_budget"])
    products = {product["sku"]: product for product in snapshot["active_products"]}
    offers = defaultdict(dict)
    for offer in snapshot["offers"]:
        offers[offer["supplier_id"]][offer["sku"]] = offer

    ranks = []
    facts = {}
    earliest = {}
    for sku, product in products.items():
        _, _, demand, _ = _demand(snapshot, sku)
        receipts = scheduled_receipts(snapshot, sku)
        stockout = first_stockout(today, product["on_hand"], demand, receipts, demand_days=DEMAND_WINDOW)
        facts[sku] = (demand, receipts, stockout)
        ranks.append((stockout or today + timedelta(days=366), sku))

    groups = {}
    spent = ZERO
    shortages = []
    for _, sku in sorted(ranks):
        product = products[sku]
        demand, receipts, stockout = facts[sku]
        if not demand or today >= deadline or not _need(today, deadline, today, product, demand, receipts):
            continue
        limit = product["cumulative_cap"] - product["ordered_units"]
        choices = []
        arrivals = []
        for supplier_id, supplier_offers in offers.items():
            offer = supplier_offers.get(sku)
            if not offer:
                continue
            days = max(offer["effective_lead_days"], overrides.get((supplier_id, sku), 0))
            arrival = today + timedelta(days=days)
            if arrival > deadline or limit < offer["moq"]:
                continue
            arrivals.append(arrival)
            group = groups.get(supplier_id)
            group_arrival = max(arrival, group["arrival"]) if group else arrival
            previous_lines = group["lines"] if group else {}
            if group and group_arrival > group["arrival"] and any(
                facts[prior_sku][2] is not None and facts[prior_sku][2] < group_arrival
                for prior_sku in previous_lines
            ):
                # Adding a slower line must not worsen an earlier priority's delivery gap.
                continue
            target = _need(today, deadline, group_arrival, product, demand, receipts)
            if not target:
                continue
            old_cost = group["cost"] if group else ZERO
            gap_days = max(0, (group_arrival - stockout).days) if stockout else 0

            # Fixture caps bound this search. Examine every pack so a feasible
            # smaller draft can be found across non-monotone price/fee tiers.
            for units in range(offer["moq"], limit + 1, offer["pack_size"]):
                lines = {**previous_lines, sku: units}
                _, subtotal, _, _, total = basket_price(supplier_offers, lines)
                if subtotal < decimal(offer["minimum_subtotal"]) or spent - old_cost + total > budget:
                    continue
                score = (gap_days, max(0, target - units), max(0, units - target),
                         total - old_cost, group_arrival, supplier_id)
                choices.append((score, lines, total, old_cost))
        if choices:
            score, lines, total, old_cost = min(choices, key=lambda choice: choice[0])
            supplier_id = score[-1]
            groups[supplier_id] = {"lines": lines, "cost": total, "arrival": score[-2]}
            spent += total - old_cost
        if not choices or score[1]:
            shortages.append({
                "sku": sku,
                "uncovered_units_at_or_after_delivery": score[1] if choices else None,
                "reason": "partial_pack_coverage" if choices else "no_feasible_basket_under_deadline_budget_and_order_rules",
            })

        earliest[sku] = min(arrivals) if arrivals else None

    orders = []
    selected = {}
    for supplier_id, group in sorted(groups.items()):
        quote = _quote(offers[supplier_id], group["lines"])
        orders.append({"supplier_id": supplier_id, "delivery_date": group["arrival"].isoformat(), **quote})
        for sku, units in group["lines"].items():
            selected[sku] = (group["arrival"], units)

    projections = []
    for _, sku in sorted(ranks):
        demand, receipts, stockout = facts[sku]
        arrival, units = selected.get(sku, (None, 0))
        with_plan = dict(receipts)
        if arrival:
            with_plan[arrival] = with_plan.get(arrival, 0) + units
        projected = first_stockout(today, products[sku]["on_hand"], demand, with_plan, demand_days=DEMAND_WINDOW)
        gap = None
        if stockout and stockout <= deadline and (arrival is None or stockout < arrival):
            earliest_day = earliest.get(sku)
            if earliest_day is None:
                gap = "no_feasible_delivery_before_deadline"
            elif stockout < earliest_day:
                gap = "stockout_before_earliest_delivery"
            elif arrival is None:
                gap = "stockout_without_planned_delivery"
            else:
                gap = "stockout_before_planned_delivery"
        projections.append({"sku": sku, "stockout_without_new_orders": stockout.isoformat() if stockout else None,
                            "stockout_with_plan": projected.isoformat() if projected else None, "delivery_gap": gap})

    return {
        "run_id": state["run_id"], "deadline": deadline.isoformat(), "orders": orders,
        "planned_cost": money(spent), "available_budget": money(budget), "remaining_budget": money(budget - spent),
        "projections": projections, "uncovered": shortages, "currency": "USD",
        "method": "Greedy earliest-stockout-first. Reprice grouped baskets and try smaller packs within caps and budget. No global optimality guarantee.",
        "lead_overrides": [{"supplier_id": supplier, "sku": sku, "lead_days": days}
                           for (supplier, sku), days in sorted(overrides.items())],
    }
