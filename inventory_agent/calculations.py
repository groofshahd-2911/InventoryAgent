"""Deterministic inventory math and supplier pricing."""

from datetime import date, timedelta
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

ZERO = Decimal(0)
CENT = Decimal("0.01")


def decimal(value):
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("Expected a finite decimal")
    return result


def money(value):
    return format(value.quantize(CENT, rounding=ROUND_HALF_UP), ".2f")


def ceil(value):
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def pack_up(units, pack):
    return ceil(decimal(units) / pack) * pack


def eoq(annual_demand, ordering_cost, annual_holding_cost):
    if min(annual_demand, ordering_cost, annual_holding_cost) < 0:
        raise ValueError("EOQ inputs must be nonnegative")
    if not annual_demand:
        return ZERO
    if not annual_holding_cost:
        raise ValueError("Annual holding cost must be positive for nonzero demand")
    return (2 * annual_demand * ordering_cost / annual_holding_cost).sqrt()


def unit_price(offer, units):
    applicable = [tier for tier in offer["price_breaks"] if tier["min_units"] <= units]
    if applicable:
        return decimal(max(applicable, key=lambda tier: tier["min_units"])["unit_price"])
    return decimal(offer["unit_price"])


def basket_price(offers, quantities):
    """Price one order, including one ordering fee and at most one shipping fee."""
    supplier = offers[next(iter(quantities))]
    lines = []
    for sku, units in sorted(quantities.items()):
        price = unit_price(offers[sku], units)
        lines.append((sku, units, price, units * price))
    subtotal = sum((line[3] for line in lines), ZERO)
    free_at = supplier["free_shipping_at"]
    shipping = ZERO if free_at is not None and subtotal >= decimal(free_at) else decimal(supplier["shipping_fee"])
    fee = decimal(supplier["order_fee"])
    return lines, subtotal, shipping, fee, subtotal + shipping + fee


def feasible_quantities(offer, limit, demand, holding_rate, target=0):
    """Pack-rounded EOQs, tier boundaries, MOQ, minimum and shipping breakpoints."""
    pack = offer["pack_size"]
    tiers = [(offer["moq"], decimal(offer["unit_price"]))]
    tiers.extend((tier["min_units"], decimal(tier["unit_price"]))
                 for tier in sorted(offer["price_breaks"], key=lambda item: item["min_units"]))
    candidates = set()
    for index, (start, price) in enumerate(tiers):
        lower = pack_up(max(start, offer["moq"]), pack)
        upper = limit
        if index + 1 < len(tiers):
            upper = min(upper, tiers[index + 1][0] - 1)
        upper = upper // pack * pack
        if lower > upper:
            continue
        points = [decimal(lower), decimal(upper), decimal(target)]
        minimum = decimal(offer["minimum_subtotal"])
        free_at = offer["free_shipping_at"]
        if price:
            points.append(minimum / price)
            if free_at is not None:
                points.append(decimal(free_at) / price)
        # EOQ differs across the paid- and free-shipping regions.
        for shipping in (ZERO, decimal(offer["shipping_fee"])):
            if price and holding_rate:
                points.append(eoq(demand, decimal(offer["order_fee"]) + shipping, price * holding_rate))
        for point in points:
            floor_pack = int((point / pack).to_integral_value(rounding=ROUND_FLOOR)) * pack
            # A pack on either side also covers discontinuities exactly on a boundary.
            for quantity in (floor_pack - pack, floor_pack, floor_pack + pack):
                if lower <= quantity <= upper:
                    candidates.add(quantity)
    return sorted(candidates)


def scheduled_receipts(snapshot, sku):
    """Stage 1 receives a PO together when its last line is due."""
    receipts = {}
    for order in snapshot["purchase_orders"]:
        if order["status"] != "sent" or not order["lines"]:
            continue
        due = max(date.fromisoformat(line["expected_date"]) for line in order["lines"])
        units = sum(line["units"] for line in order["lines"] if line["sku"] == sku)
        if units:
            receipts[due] = receipts.get(due, 0) + units
    return receipts


@dataclass(frozen=True)
class ProjectionDay:
    date: date
    on_hand: int
    unmet: int


def project_inventory(today, on_hand, demand_units, receipts, horizon, demand_days=1):
    """Project fulfilled and lost sales using integer units scaled by demand_days."""
    # Scale stock by the demand window to preserve exact depletion dates
    # even when average daily demand has a repeating decimal expansion.
    balance = on_hand * demand_days
    for offset in range(horizon):
        day = today + timedelta(days=offset)
        available = balance + receipts.get(day, 0) * demand_days
        balance = max(0, available - demand_units)
        yield ProjectionDay(day, balance, max(0, demand_units - available))


def first_stockout(today, on_hand, demand_units, receipts, horizon=366, demand_days=1):
    """Return first end-of-day depletion, even if all demand that day was met."""
    return next((day.date for day in project_inventory(today, on_hand, demand_units, receipts,
                                                       horizon, demand_days)
                 if demand_units and day.on_hand == 0), None)
