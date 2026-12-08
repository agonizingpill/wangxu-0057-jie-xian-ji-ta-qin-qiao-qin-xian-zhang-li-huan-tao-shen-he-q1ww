-- Per-instrument action calibration builds on signed rack-return vouchers.
-- One estimate sheet per workshop order: retries (HTTP redelivery or duplicate
-- queued jobs) replay the original sheet instead of issuing another one.
CREATE UNIQUE INDEX IF NOT EXISTS one_prediction_per_order ON fit_predictions(order_code);

-- Calibration reads every signed voucher of an instrument across its orders.
CREATE INDEX IF NOT EXISTS work_orders_instrument_idx ON work_orders(instrument);

-- Signed vouchers are the only admissible calibration evidence; this index
-- supports the unsigned-tune exclusion check.
CREATE INDEX IF NOT EXISTS instrument_tunes_order_idx ON instrument_tunes(order_code);
