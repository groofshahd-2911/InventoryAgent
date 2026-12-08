"""Operator utilities. Keep these out of the model tool registry."""

from postgrest.exceptions import APIError

from .service import _date, _uuid

SCENARIOS = frozenset({"disruption", "anomaly", "consolidation", "budget", "injection"})


class ScenarioResetRejected(RuntimeError):
    """PostgreSQL returned a confirmed reset rejection."""


def reset_scenario(service, scenario):
    """Reset the chosen demo scenario using the trusted Supabase client."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")
    try:
        return service._rpc("inventory_reset", {"p_scenario": scenario})
    except APIError as error:
        if error.code == "21000" and error.message == "DELETE requires a WHERE clause":
            raise ScenarioResetRejected(
                "Reset rejected (SQLSTATE 21000). PostgreSQL requires scoped deletes in inventory_reset. "
                "The reset transaction was rolled back. Apply the reviewed database correction before retrying."
            ) from None
        raise


def set_supplier_message_seed(connection, run_id, seed):
    """Set the operator's seed before the first advance of a fresh run."""
    if type(seed) is not int or not -(2**31) <= seed < 2**31:
        raise ValueError("Use a signed 32-bit integer for the supplier message seed")
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("select inventory.set_supplier_message_seed(%s::uuid,%s::integer)", (_uuid(run_id), seed))


def receive_due(connection, run_id, target_date=None):
    """Advance the clock with daily sales and receipts, or receive today only.

    Pass a trusted psycopg connection whose active role can execute the
    private inventory functions. Keep connection credentials in notebook
    secrets. The Supabase HTTP client cannot call these private functions.
    """
    run = _uuid(run_id)
    with connection.transaction(), connection.cursor() as cursor:
        if target_date is None:
            cursor.execute("select inventory.receive_due_orders(%s::uuid) as received", (run,))
        else:
            cursor.execute("select inventory.advance_clock_with_receipts(%s::uuid,%s::date) as received",
                           (run, _date(target_date)))
        row = cursor.fetchone()
        return row["received"] if isinstance(row, dict) else row[0]
