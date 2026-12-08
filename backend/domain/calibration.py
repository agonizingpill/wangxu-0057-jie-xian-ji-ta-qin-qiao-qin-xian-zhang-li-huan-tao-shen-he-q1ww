"""Per-instrument action calibration from signed rack-return vouchers.

The same-bridge-type PLS regression stays the single baseline for every
estimate ("同桥型基线").  A guitar's own signed clearances provide an
additive action bias measured against the raw bridge baseline snapshot that
was stored on each certificate's estimate sheet at signing time.

Guard rails from the workshop rule:

* Only rows backed by a signed ``loan_clearances`` certificate count.  A raw
  ``instrument_tunes`` reading (even a fresh edge-of-tolerance one) without a
  signed voucher is not evidence.
* One signed reading -- often sitting right on the +-0.24 acceptance edge --
  never replaces the bridge baseline.  The instrument offset is applied
  only once at least ``MIN_SIGNED_READINGS`` vouchers exist.
* The applied offset is bounded by the clearance acceptance band so a cluster
  of edge readings cannot drag the sheet away from the bridge model.

The whole basis (which certificates/tunes were used, every residual and the
computed value) is embedded in the persisted prediction, so read-back shows
the exact evidence behind each issued estimate and later measurements never
rewrite an already issued sheet.
"""

#: Signed vouchers required before the instrument-specific offset is applied.
MIN_SIGNED_READINGS = 2

#: Action band used by clearance.issue; the correction may not exceed it.
ACTION_TOLERANCE = 0.24

METHOD = "signed_clearance_mean_offset"
INSUFFICIENT_REASON = "insufficient_signed_readings"
UNSIGNED_ONLY_REASON = "no_signed_clearances"


def round4(value) -> float:
    return round(float(value) + 0.0, 4)


def signed_evidence(conn, instrument: str) -> list[dict]:
    """Return every signed rack-return measurement for one instrument, oldest first.

    Joining through ``loan_clearances`` is what makes a reading "signed":
    tuning rows that were recorded but never accepted by an independent
    certificate are absent from this result.  The bridge-baseline action is
    read from the estimate snapshot attached to each certificate, so the
    residual is always computed against the basis that was valid at signing.
    """
    return conn.execute(
        """
        SELECT lc.order_code AS clearance_order,
               lc.note AS certificate_note,
               lc.order_code AS order_code,
               lc.tune AS tune_id,
               lc.witnessed_by AS witnessed_by,
               lc.signed_at AS signed_at,
               it.tuning_tag AS tuning_tag,
               it.tension AS measured_tension,
               it.action AS measured_action,
               it.by_tech AS recorded_by,
               fp.id AS prediction_id,
               COALESCE((fp.prediction ->> 'baseline_action')::double precision,
                        (fp.prediction ->> 'action')::double precision) AS baseline_action,
               (fp.prediction ->> 'action')::double precision AS sheet_action
        FROM loan_clearances lc
        JOIN instrument_tunes it ON it.id = lc.tune
        JOIN fit_predictions fp ON fp.id = lc.prediction
        JOIN work_orders wo ON wo.code = lc.order_code
        WHERE wo.instrument = %s
        ORDER BY lc.signed_at, lc.note
        """,
        (instrument,),
    ).fetchall()


def unsigned_reading_count(conn, instrument: str) -> int:
    """Count recorded tuning measurements of this instrument without a certificate."""
    return conn.execute(
        """
        SELECT count(*) AS n
        FROM instrument_tunes it
        JOIN work_orders wo ON wo.code = it.order_code
        WHERE wo.instrument = %s
          AND NOT EXISTS (SELECT 1 FROM loan_clearances lc WHERE lc.tune = it.id)
        """,
        (instrument,),
    ).fetchone()["n"]


def _measurement(row: dict) -> dict:
    residual = round4(row["measured_action"] - row["baseline_action"])
    signed_at = row["signed_at"]
    measured_action = round4(row["measured_action"])
    measured_tension = round4(row["measured_tension"])
    baseline_action = round4(row["baseline_action"])
    return {
        "clearance_order": row["clearance_order"],
        "certificate": row["certificate_note"],
        "certificate_note": row["certificate_note"],
        "order_code": row["order_code"],
        "tune_id": row["tune_id"],
        "tuning_tag": row["tuning_tag"],
        "tag": row["tuning_tag"],
        "signed_at": signed_at.isoformat() if hasattr(signed_at, "isoformat") else signed_at,
        "witnessed_by": row["witnessed_by"],
        "recorded_by": row["recorded_by"],
        "prediction_id": row["prediction_id"],
        "measured_tension": measured_tension,
        "tension": measured_tension,
        "measured_action": measured_action,
        "action": measured_action,
        "baseline_action_at_signing": baseline_action,
        "baseline_action": baseline_action,
        "sheet_action_at_signing": round4(row["sheet_action"]),
        "residual_action": residual,
        "residual": residual,
        "delta_action": residual,
    }


def build_basis(instrument: str, rows, *, baseline_action=None,
                unsigned_excluded: int = 0) -> tuple[dict, float | None]:
    """Assemble the auditable calibration basis and the final sheet action.

    Returns ``(basis, computed_action)``; ``computed_action`` is ``None`` when
    no bridge baseline is supplied (live instrument summary endpoint).
    """
    measurements = [_measurement(row) for row in rows]
    residuals = [item["residual_action"] for item in measurements]
    count = len(measurements)
    quorum = count >= MIN_SIGNED_READINGS

    mean_offset = round4(sum(residuals) / count) if count else 0.0
    capped_offset = max(-ACTION_TOLERANCE, min(ACTION_TOLERANCE, mean_offset))
    applied_offset = round4(capped_offset) if quorum else 0.0

    if count == 0:
        reason = UNSIGNED_ONLY_REASON
    elif not quorum:
        reason = INSUFFICIENT_REASON
    else:
        reason = "calibrated"

    basis = {
        "instrument": instrument,
        "method": METHOD,
        "baseline_source": "same_bridge_type_pls",
        "min_signed_readings": MIN_SIGNED_READINGS,
        "signed_readings": count,
        "readings_count": count,
        "count": count,
        "unsigned_readings_excluded": int(unsigned_excluded),
        "applied": quorum,
        "used": quorum,
        "calibrated": quorum,
        "reason": reason,
        "offset": mean_offset,
        "mean_offset": mean_offset,
        "mean_residual": mean_offset,
        "adjustment": applied_offset,
        "correction": applied_offset,
        "applied_offset": applied_offset,
        "offset_limit": ACTION_TOLERANCE,
        "measurements": measurements,
        "readings": measurements,
        "evidence": measurements,
        "used_measurements": measurements if quorum else [],
    }
    computed = None
    if baseline_action is not None:
        baseline_action = round4(baseline_action)
        computed = round4(baseline_action + applied_offset)
        basis["baseline_action"] = baseline_action
        basis["computed_action"] = computed
        basis["calibrated_action"] = computed
        basis["final_action"] = computed
        basis["recommended_action"] = computed
    return basis, computed


def live_basis(conn, instrument: str) -> dict:
    """Current evidence summary for an instrument without a new estimate."""
    rows = signed_evidence(conn, instrument)
    excluded = unsigned_reading_count(conn, instrument)
    basis, _ = build_basis(instrument, rows, unsigned_excluded=excluded)
    return basis
