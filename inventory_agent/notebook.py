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


def receive_due(connection, run_id, target_date=None):
    """Advance the clock optionally, then receive due POs atomically.

    Pass a trusted psycopg connection whose active role can execute the
    private inventory functions. Keep connection credentials in notebook
    secrets. The Supabase HTTP client cannot call these private functions.
    """
    run = _uuid(run_id)
    with connection.transaction(), connection.cursor() as cursor:
        if target_date is not None:
            cursor.execute("select inventory.advance_clock(%s::uuid,%s::date)", (run, _date(target_date)))
        cursor.execute("select inventory.receive_due_orders(%s::uuid)", (run,))
        row = cursor.fetchone()
        return row["receive_due_orders"] if isinstance(row, dict) else row[0]
