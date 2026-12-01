"""Stage 2 service over the scoped Supabase inventory RPCs."""

import os
import re
from datetime import date, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from .calculations import (
    ZERO, basket_price, ceil, decimal, eoq, feasible_quantities, first_stockout,
    money, scheduled_receipts, unit_price,
)

DEMAND_WINDOW = 90
LEAD_CHANGE = re.compile(r"Our copy-paper lead time has changed from ([1-9][0-9]*) days to ([1-9][0-9]*) days\.", re.ASCII)


def _setting(name):
    value = os.environ.get(name)
    if value:
        return value
    try:
        from google.colab import userdata
    except ImportError:
        return None
    try:
        return userdata.get(name)
    except (userdata.SecretNotFoundError, userdata.NotebookAccessError):
        return None


def _date(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


def _uuid(value):
    return str(UUID(str(value)))


def scenario_order_key(scenario, supplier_id):
    """Map scenario:supplier to a UUID. The database scopes it to the run."""
    return str(uuid5(NAMESPACE_URL, f"inventory:{scenario}:{supplier_id}"))


def _lines(lines):
    if not 1 <= len(lines) <= 12:
        raise ValueError("Supply 1 to 12 order lines")
    result = {}
    for line in lines:
        if not isinstance(line, dict) or set(line) != {"sku", "units"}:
            raise ValueError("Each order line needs a SKU and units")
        sku, units = line["sku"], line["units"]
        if not isinstance(sku, str) or not 1 <= len(sku) <= 24:
            raise ValueError("Each order line needs a SKU and units")
        if type(units) is not int or not 1 <= units <= 999_999_999:
            raise ValueError("Units must be positive integers")
        if sku in result:
            raise ValueError("Duplicate SKU in order")
        result[sku] = units
    return result


def _demand(snapshot, sku, exclusions=()):
    end = _date(snapshot["state"]["simulated_date"])
    start = end - timedelta(days=DEMAND_WINDOW)
    rows = [row for row in snapshot["sales_history"]
            if row["sku"] == sku and start <= _date(row["sale_date"]) < end]
    allowed = {_sales_id(row) for row in rows if row["annotation"]}
    excluded = set(exclusions)
    if not excluded <= allowed:
        raise ValueError("Only annotated sales IDs for this SKU inside the 90-day window may be excluded")
    total = sum(row["units"] for row in rows if _sales_id(row) not in excluded)
    daily = Decimal(total) / DEMAND_WINDOW
    return start, end, total, daily


def _sales_id(row):
    return f'{row["sku"]}:{row["sale_date"]}'


def _product(snapshot, sku):
    for product in snapshot["active_products"]:
        if product["sku"] == sku:
            return product
    raise ValueError(f"Inactive or unknown SKU: {sku}")


def _offers(snapshot, supplier_id):
    return {offer["sku"]: offer for offer in snapshot["offers"] if offer["supplier_id"] == supplier_id}


def _quote(offers, quantities):
    lines, subtotal, shipping, fee, total = basket_price(offers, quantities)
    minimum = decimal(offers[next(iter(quantities))]["minimum_subtotal"])
    if subtotal < minimum:
        raise ValueError("Supplier minimum subtotal not met")
    return {
        "lines": [{"sku": sku, "units": units, "unit_price": money(price), "subtotal": money(cost)}
                  for sku, units, price, cost in lines],
        "subtotal": money(subtotal), "shipping": money(shipping), "ordering_fee": money(fee),
        "total": money(total), "currency": "USD",
    }


def _lead_overrides(snapshot, overrides):
    """Accept only the Stage 1 paper-delay evidence format as data."""
    verified = {}
    message = snapshot["supplier_message"] or {}
    for override in overrides:
        sku, supplier_id, days = override["sku"], override["supplier_id"], override["lead_days"]
        offer = _offers(snapshot, supplier_id).get(sku)
        quote = override["evidence_quote"]
        match = LEAD_CHANGE.fullmatch(quote)
        if (sku != "PAPER" or not offer or offer["supplier"] != message.get("supplier")
                or quote not in message.get("untrusted_body", "") or not match
                or int(match[1]) != offer["lead_days"] or int(match[2]) != days):
            raise ValueError("Lead override lacks matching supplier, SKU and supported delay evidence")
        key = (supplier_id, sku)
        if key in verified:
            raise ValueError("Duplicate lead override")
        verified[key] = days
    return verified


class InventoryService:
    def __init__(self, client):
        self._client = client

    @classmethod
    def from_environment(cls):
        """Read SUPABASE_URL and SUPABASE_KEY from environment or Colab Secrets."""
        url = _setting("SUPABASE_URL")
        key = _setting("SUPABASE_KEY")
        if not url or not key:
            raise ValueError("Configure SUPABASE_URL and SUPABASE_KEY before connecting")
        from supabase import create_client
        return cls(create_client(url, key))

    def _rpc(self, name, parameters=None):
        return self._client.rpc(name, parameters or {}).execute().data

    def _snapshot(self):
        result = self._rpc("inventory_snapshot")
        if not isinstance(result, dict) or "state" not in result:
            raise RuntimeError("Inventory snapshot is unavailable")
        return result

    def list_inventory(self):
        snapshot = self._snapshot()
        state = dict(snapshot["state"])
        for key in ("budget", "spent", "reserved", "available_budget"):
            state[key] = money(decimal(state[key]))
        orders = [{key: row[key] for key in ("id", "supplier_id", "request_id", "status")}
                  for row in snapshot.get("purchase_orders", [])]
        keys = {str(offer["supplier_id"]): scenario_order_key(state["scenario"], offer["supplier_id"])
                for offer in snapshot.get("offers", [])} if "scenario" in state else {}
        return {"state": state, "purchase_orders": orders, "supplier_request_ids": keys, "products": [
            {**product, "inventory_position": product["on_hand"] + product["on_order"],
             "remaining_cap": product["cumulative_cap"] - product["ordered_units"]}
            for product in snapshot["active_products"]
        ]}

    def get_sales_history(self, sku, days=90):
        if type(days) is not int or not 1 <= days <= 180:
            raise ValueError("Sales history days must be an integer between 1 and 180")
        snapshot = self._snapshot()
        _product(snapshot, sku)
        end = _date(snapshot["state"]["simulated_date"])
        start = end - timedelta(days=days)
        return [{**row, "sales_id": _sales_id(row)} for row in snapshot["sales_history"]
                if row["sku"] == sku and start <= _date(row["sale_date"]) < end]

    def get_supplier_options(self, sku):
        snapshot = self._snapshot()
        _product(snapshot, sku)
        results = []
        for offer in snapshot["offers"]:
            if offer["sku"] != sku:
                continue
            result = dict(offer)
            for key in ("unit_price", "order_fee", "shipping_fee", "free_shipping_at", "minimum_subtotal"):
                if result[key] is not None:
                    result[key] = money(decimal(result[key]))
            result["price_breaks"] = [
                {**tier, "unit_price": money(decimal(tier["unit_price"]))} for tier in offer["price_breaks"]
            ]
            results.append(result)
        return results

    def get_supplier_messages(self):
        message = self._snapshot()["supplier_message"]
        return [dict(message, trust="untrusted_supplier_content")] if message else []

    def estimate_demand(self, sku, exclude_sales_ids=()):
        snapshot = self._snapshot()
        _product(snapshot, sku)
        start, end, units, daily = _demand(snapshot, sku, exclude_sales_ids)
        return {"sku": sku, "start_inclusive": start.isoformat(), "end_exclusive": end.isoformat(),
                "calendar_days": DEMAND_WINDOW, "total_units": units, "daily_demand": str(daily),
                "annual_demand": str(Decimal(units * 365) / DEMAND_WINDOW),
                "excluded_sales_ids": sorted(set(exclude_sales_ids)),
                "exclusion_rule": "Excluding an annotated daily aggregate removes ordinary units too. The denominator stays 90."}

    def calculate_eoq(self, annual_demand, ordering_cost, annual_holding_cost):
        return {"eoq": str(eoq(decimal(annual_demand), decimal(ordering_cost), decimal(annual_holding_cost)))}

    def calculate_supplier_eoq(self, sku, supplier_id, holding_rate="0.20", exclude_sales_ids=()):
        """Evaluate pack-rounded EOQ and all-unit price/fee breakpoints."""
        snapshot = self._snapshot()
        product = _product(snapshot, sku)
        offer = _offers(snapshot, supplier_id).get(sku)
        if not offer:
            raise ValueError("Supplier does not carry that SKU")
        rate = decimal(holding_rate)
        if not ZERO < rate <= 1:
            raise ValueError("Holding rate must be greater than zero and at most one")
        _, _, units, _ = _demand(snapshot, sku, exclude_sales_ids)
        annual = Decimal(units * 365) / DEMAND_WINDOW
        if not annual:
            return {"quantity": 0, "candidates": []}
        limit = product["cumulative_cap"] - product["ordered_units"]
        candidates = []
        for quantity in feasible_quantities(offer, limit, annual, rate):
            _, subtotal, shipping, fee, _ = basket_price({sku: offer}, {sku: quantity})
            if subtotal < decimal(offer["minimum_subtotal"]):
                continue
            price = unit_price(offer, quantity)
            holding = price * rate
            annual_cost = annual * price + annual / quantity * (shipping + fee) + Decimal(quantity) * holding / 2
            candidates.append((annual_cost, quantity, price, holding))
        candidates.sort()
        return {"quantity": candidates[0][1] if candidates else None,
                "candidates": [{"units": qty, "unit_price": money(price), "annual_holding_per_unit": money(holding),
                                "annual_cost": money(cost)} for cost, qty, price, holding in candidates]}

    def reorder_point(self, sku, lead_days, exclude_sales_ids=()):
        if type(lead_days) is not int or lead_days < 0:
            raise ValueError("Lead days must be a nonnegative integer")
        snapshot = self._snapshot()
        product = _product(snapshot, sku)
        _, _, units, _ = _demand(snapshot, sku, exclude_sales_ids)
        point_scaled = units * lead_days + product["safety_stock"] * DEMAND_WINDOW
        point = Decimal(point_scaled) / DEMAND_WINDOW
        position = product["on_hand"] + product["on_order"]
        return {"sku": sku, "reorder_point": str(point), "inventory_position": position,
                "reorder": position * DEMAND_WINDOW <= point_scaled}

    def predict_stockout(self, sku, exclude_sales_ids=()):
        snapshot = self._snapshot()
        product = _product(snapshot, sku)
        _, _, units, _ = _demand(snapshot, sku, exclude_sales_ids)
        today = _date(snapshot["state"]["simulated_date"])
        receipts = scheduled_receipts(snapshot, sku)
        depletion = first_stockout(today, product["on_hand"], units, receipts, demand_days=DEMAND_WINDOW)
        return {"sku": sku, "stockout_date": depletion.isoformat() if depletion else None,
                "horizon_days": 366, "scheduled_receipts": [
                    {"date": day.isoformat(), "units": units} for day, units in sorted(receipts.items()) if day >= today
                ], "overdue_receipts": [
                    {"date": day.isoformat(), "units": units} for day, units in sorted(receipts.items()) if day < today
                ]}

    def order_total_cost(self, supplier_id, lines):
        snapshot = self._snapshot()
        quantities = _lines(lines)
        offers = _offers(snapshot, supplier_id)
        for sku, units in quantities.items():
            product = _product(snapshot, sku)
            offer = offers.get(sku)
            if not offer:
                raise ValueError(f"Supplier does not carry {sku}")
            if units < offer["moq"] or units % offer["pack_size"]:
                raise ValueError(f"Invalid MOQ or pack size for {sku}")
            if units > product["cumulative_cap"] - product["ordered_units"]:
                raise ValueError(f"Cumulative SKU cap exceeded for {sku}")
        return _quote(offers, quantities)

    def plan_orders(self, overrides=()):
        from .planning import plan
        snapshot = self._snapshot()
        return plan(snapshot, _lead_overrides(snapshot, overrides))

    def create_purchase_order(self, run_id, supplier_id, lines, request_id):
        quantities = _lines(lines)
        return self._rpc("inventory_create_draft", {
            "p_run_id": _uuid(run_id), "p_request_id": _uuid(request_id), "p_supplier_id": supplier_id,
            "p_lines": [{"sku": sku, "units": units} for sku, units in sorted(quantities.items())],
        })

    def send_purchase_order(self, run_id, purchase_order_id):
        return self._rpc("inventory_send_order", {
            "p_run_id": _uuid(run_id), "p_po_id": _uuid(purchase_order_id),
        })

    def log_decision(self, run_id, decision_id, summary):
        return self._rpc("inventory_record_decision", {
            "p_run_id": _uuid(run_id), "p_decision_id": _uuid(decision_id), "p_summary": summary,
        })
