"""Save scope-checked predictions tied to the selected guitar and sealed kit.

The bridge-type PLS result is the baseline.  When the instrument already has
enough signed rack-return vouchers, its own measured action bias is layered on
top and the full evidence basis is persisted with the sheet so read-back can
audit exactly which measurements produced the issued 弦距.
"""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import bridge_book, calibration, history, orders, pls_model


def _existing(conn, order):
    return conn.execute(
        "SELECT * FROM fit_predictions WHERE order_code=%s ORDER BY id LIMIT 1",
        (order,),
    ).fetchone()


def run(conn, order):
    pending = orders.get(conn, order, lock=True)

    # Retry/idempotency: a repeated estimate request or a redelivered job
    # replays the sheet already issued for this order.  The stored basis is
    # the original one -- later measurements must not rewrite an issued sheet.
    existing = _existing(conn, order)
    if existing is not None:
        return existing

    if pending["state"] != "planned":
        raise DomainError(409, "Bench plan has already been consumed")

    guitar = bridge_book.guitar(conn, pending["instrument"], lock=True)
    kit = bridge_book.kit(conn, pending["kit"])
    sample = history.load(conn, guitar["bridge_type"])
    prediction, digest = pls_model.infer({**kit, **guitar}, sample)

    # Signed-only instrument calibration.  Holding the instrument row lock
    # serializes this read against certificate issuance (clearance.issue takes
    # the same lock), so a voucher signed concurrently is either durably part
    # of the basis or visibly not counted -- never an unsigned tune.
    evidence = calibration.signed_evidence(conn, guitar["code"])
    excluded = calibration.unsigned_reading_count(conn, guitar["code"])
    basis, action = calibration.build_basis(
        guitar["code"], evidence,
        baseline_action=prediction["action"],
        unsigned_excluded=excluded,
    )

    prediction["baseline_action"] = prediction["action"]
    prediction["baseline_tension"] = prediction["tension"]
    prediction["action"] = action
    prediction["calibration"] = basis

    return conn.execute(
        "INSERT INTO fit_predictions(order_code,prediction,corpus_hash) VALUES(%s,%s,%s) RETURNING *",
        (order, Jsonb(prediction), digest),
    ).fetchone()


def get(conn, ident):
    row = conn.execute("SELECT * FROM fit_predictions WHERE id=%s", (ident,)).fetchone()
    if row is None:
        raise DomainError(404, "String fit prediction not found")
    return row


def list_for_order(conn, code):
    orders.get(conn, code)
    return conn.execute(
        "SELECT * FROM fit_predictions WHERE order_code=%s ORDER BY id DESC",
        (code,),
    ).fetchall()
