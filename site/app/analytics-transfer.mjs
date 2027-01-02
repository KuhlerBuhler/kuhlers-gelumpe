import { analyticsIdentity, connectionEnvironment, getConsent, isAnalyticsFeature, isTransferRoute, track } from "./analytics.mjs";

const OUTCOMES = new Set(["success", "cancelled", "error", "initiated", "unavailable"]);
const ERRORS = new Set(["cancelled", "unavailable", "failed"]);

/** A transfer has one attempt and at most one terminal result. */
export function beginTransfer(meta, { capture = track, uuid = () => globalThis.crypto.randomUUID() } = {}) {
  if (!isAnalyticsFeature(meta?.feature) || !isTransferRoute(meta?.route)) return () => {};
  let props;
  try {
    props = { feature: meta.feature, route: meta.route, attempt_id: uuid() };
    if (meta.route === "usb" && capture === track) props.connection = connectionEnvironment();
    if (typeof meta.item_id === "string" && /^[a-z0-9][a-z0-9_.-]{0,79}$/i.test(meta.item_id)) props.item_id = meta.item_id;
    if (meta.effect_kind === "ifx" || meta.effect_kind === "mfx") props.effect_kind = meta.effect_kind;
    if (Number.isInteger(meta.slot) && meta.slot >= 0 && meta.slot <= 1023) props.slot = meta.slot;
  } catch { return () => {}; }
  const emit = (event, values) => {
    try { const accepted = capture(event, values); Promise.resolve(accepted).catch(() => {}); return accepted !== false; } catch { return false; }
  };
  if (!emit("transfer_started", { ...props })) return () => {};
  const identity = capture === track ? analyticsIdentity() : null;
  let finished = false;
  return (outcome, result = {}) => {
    if (finished || !OUTCOMES.has(outcome)) return;
    finished = true;
    if (capture === track && analyticsIdentity() !== identity) return;
    const values = { ...props, outcome };
    if (isTransferRoute(result.route)) values.route = result.route;
    if (ERRORS.has(result.error_code)) values.error_code = result.error_code;
    emit("transfer_result", values);
  };
}

export function beginOperation(feature, step, item_id) {
  if (!getConsent().app || !globalThis.crypto?.randomUUID) return () => {};
  const values = { feature, step, attempt_id: crypto.randomUUID(), item_id };
  if (!track("operation_started", values)) return () => {};
  const identity = analyticsIdentity();
  let finished = false;
  return (outcome, count) => {
    if (finished || analyticsIdentity() !== identity) return;
    finished = true;
    track("operation_result", { ...values, outcome, count, error_code: outcome === "error" ? "failed" : undefined });
  };
}
