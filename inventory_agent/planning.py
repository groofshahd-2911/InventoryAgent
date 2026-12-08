"""Urgency-first, arrival-aware planning from one immutable scenario snapshot."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from .calculations import ZERO, basket_price, decimal, money, project_inventory, scheduled_receipts
from .service import DEMAND_WINDOW, _date, _demand, _quote


def _need(timeline, arrival, safety_stock):
    """Size an arrival to prevent losses from that date onward and cover safety stock."""
    missed = deficit = 0
    for day in timeline:
        if day.date >= arrival:
            missed += day.unmet
            deficit = max(deficit, safety_stock * DEMAND_WINDOW + missed - day.on_hand)
    return (deficit + DEMAND_WINDOW - 1) // DEMAND_WINDOW


def _first_shortage(timeline):
    return next((day.date for day in timeline if day.unmet), None)


def _units(scaled):
    return str(Decimal(scaled) / DEMAND_WINDOW)


def plan(snapshot, overrides):
    state = snapshot["state"]
    today, deadline = _date(state["simulated_date"]), _date(state["deadline"])
    horizon = max(0, (deadline - today).days + 1)
    budget = decimal(state["available_budget"])
    products = {product["sku"]: product for product in snapshot["active_products"]}
    offers = defaultdict(dict)
    for offer in snapshot["offers"]:
        offers[offer["supplier_id"]][offer["sku"]] = offer

    def project(sku, demand, receipts, days, arrival=None, units=0):
        schedule = dict(receipts)
        if arrival is not None:
            schedule[arrival] = schedule.get(arrival, 0) + units
        return list(project_inventory(today, products[sku]["on_hand"], demand, schedule, days, DEMAND_WINDOW))

    ranks = []
    facts = {}
    for sku, product in products.items():
        _, _, demand, _ = _demand(snapshot, sku)
        receipts = scheduled_receipts(snapshot, sku)
        timeline = project(sku, demand, receipts, max(horizon, 366))
        stockout = _first_shortage(timeline)
        facts[sku] = (demand, receipts, stockout, timeline[:horizon])
        ranks.append((stockout or today + timedelta(days=366), sku))

    groups = {}
    spent = ZERO
    earliest = {}
    budget_gaps = {}
    target_gaps = {}
    for _, sku in sorted(ranks):
        product = products[sku]
        demand, receipts, stockout, timeline = facts[sku]
        safety = product["safety_stock"]
        if not demand or not _need(timeline, today, safety):
            continue
        limit = product["cumulative_cap"] - product["ordered_units"]
        choices = []
        legal_arrivals = []
        baseline_loss = sum(day.unmet for day in timeline)
        best_legal_loss = best_affordable_loss = baseline_loss
        best_legal_target_gap = best_affordable_target_gap = _need(timeline, today, safety)

        for supplier_id, supplier_offers in offers.items():
            offer = supplier_offers.get(sku)
            if not offer:
                continue
            days = max(offer["effective_lead_days"], overrides.get((supplier_id, sku), 0))
            arrival = today + timedelta(days=days)
            if arrival > deadline or limit < offer["moq"]:
                continue
            group = groups.get(supplier_id)
            group_arrival = max(arrival, group["arrival"]) if group else arrival
            previous_lines = group["lines"] if group else {}
            if group and group_arrival > group["arrival"] and any(
                facts[prior_sku][2] is not None and facts[prior_sku][2] < group_arrival
                for prior_sku in previous_lines
            ):
                continue

            target = _need(timeline, group_arrival, safety)
            old_cost = group["cost"] if group else ZERO
            missed_before = sum(day.unmet for day in timeline if day.date < group_arrival)
            largest_legal = largest_affordable = 0
            # Cost may be non-monotonic at a discount or free-shipping threshold.
            for units in range(offer["moq"], limit + 1, offer["pack_size"]):
                lines = {**previous_lines, sku: units}
                _, subtotal, _, _, total = basket_price(supplier_offers, lines)
                if subtotal < decimal(offer["minimum_subtotal"]):
                    continue
                largest_legal = units
                if spent - old_cost + total > budget:
                    continue
                largest_affordable = units
                if target:
                    score = (missed_before, max(0, target - units), max(0, units - target),
                             total - old_cost, group_arrival, supplier_id)
                    choices.append((score, lines, total, old_cost))

            if largest_legal:
                legal_arrivals.append(group_arrival)
                best_legal_loss = min(best_legal_loss, sum(day.unmet for day in
                    project(sku, demand, receipts, horizon, group_arrival, largest_legal)))
                best_legal_target_gap = min(best_legal_target_gap, max(0, target - largest_legal))
            if largest_affordable:
                best_affordable_loss = min(best_affordable_loss, sum(day.unmet for day in
                    project(sku, demand, receipts, horizon, group_arrival, largest_affordable)))
                best_affordable_target_gap = min(best_affordable_target_gap, max(0, target - largest_affordable))

        if choices:
            score, lines, total, old_cost = min(choices, key=lambda choice: choice[0])
            groups[score[-1]] = {"lines": lines, "cost": total, "arrival": score[-2]}
            spent += total - old_cost
        earliest[sku] = min(legal_arrivals) if legal_arrivals else None
        budget_gaps[sku] = best_affordable_loss - best_legal_loss
        target_gaps[sku] = best_affordable_target_gap > best_legal_target_gap

    orders = []
    selected = {}
    for supplier_id, group in sorted(groups.items()):
        quote = _quote(offers[supplier_id], group["lines"])
        orders.append({"supplier_id": supplier_id, "delivery_date": group["arrival"].isoformat(), **quote})
        for sku, units in group["lines"].items():
            selected[sku] = (group["arrival"], units)

    projections = []
    shortages = []
    for _, sku in sorted(ranks):
        demand, receipts, stockout, baseline = facts[sku]
        arrival, units = selected.get(sku, (None, 0))
        with_plan = project(sku, demand, receipts, max(horizon, 366), arrival, units)
        projected = _first_shortage(with_plan)
        before = sum(day.unmet for day in baseline)
        after = sum(day.unmet for day in with_plan[:horizon])
        earliest_day = earliest.get(sku)
        unavoidable = sum(day.unmet for day in baseline if earliest_day is None or day.date < earliest_day)
        budget_limited = min(after, budget_gaps.get(sku, 0))
        gap = None
        if stockout and stockout <= deadline and (arrival is None or stockout < arrival):
            if earliest_day is None:
                gap = "no_feasible_delivery_before_deadline"
            elif stockout < earliest_day:
                gap = "stockout_before_earliest_delivery"
            elif arrival is None:
                gap = "stockout_without_planned_delivery"
            else:
                gap = "stockout_before_planned_delivery"

        safety_gap = max(0, _need(baseline, arrival or today, products[sku]["safety_stock"]) - units) if demand else 0
        if after or safety_gap:
            reason = ("insufficient_budget" if budget_limited or target_gaps.get(sku)
                      else gap or "insufficient_feasible_quantity")
            shortages.append({"sku": sku, "uncovered_units_at_or_after_delivery": safety_gap,
                              "unmet_demand_through_deadline": _units(after), "reason": reason})

        projections.append({
            "sku": sku, "stockout_without_new_orders": stockout.isoformat() if stockout else None,
            "stockout_with_plan": projected.isoformat() if projected else None, "delivery_gap": gap,
            "unmet_without_orders_through_deadline": _units(before),
            "unmet_with_plan_through_deadline": _units(after),
            "prevented_unmet_units": _units(before - after),
            "unavoidable_before_earliest_delivery_units": _units(unavoidable),
            "budget_limited_units": _units(budget_limited),
            "earliest_feasible_delivery": earliest_day.isoformat() if earliest_day else None,
            "existing_incoming_through_deadline": sum(units for day, units in receipts.items() if today <= day <= deadline),
            "shortages_before_existing_arrivals": [
                {"arrival": due.isoformat(),
                 "unmet_without_orders": _units(sum(day.unmet for day in baseline if day.date < due)),
                 "unmet_with_plan": _units(sum(day.unmet for day in with_plan[:horizon] if day.date < due))}
                for due in sorted(receipts) if today <= due <= deadline
            ],
        })

    return {
        "run_id": state["run_id"], "deadline": deadline.isoformat(), "orders": orders,
        "planning_status": "deadline_passed" if today > deadline else "within_deadline",
        "planned_cost": money(spent), "available_budget": money(budget), "remaining_budget": money(budget - spent),
        "projections": projections, "uncovered": shortages, "currency": "USD",
        "method": "Greedy earliest-shortage-first. Credit receipts on arrival, keep past unmet demand, "
                  "and compare affordable and unrestricted packs per SKU. No global optimality guarantee.",
        "lead_overrides": [{"supplier_id": supplier, "sku": sku, "lead_days": days}
                           for (supplier, sku), days in sorted(overrides.items())],
    }
