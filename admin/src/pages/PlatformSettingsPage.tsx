import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { ErrorBanner, Loading, ValidationBanner } from "../components/ui";
import { getPlatformSettings, updatePlatformSettings } from "../lib/adminApi";
import {
  MAX_REASON_LENGTH,
  validatePlatformSettings,
  type PlatformSettingsFormInput,
} from "../lib/validation";
import type { PlatformSettings } from "../types/admin";

function toFormState(s: PlatformSettings): Required<PlatformSettingsFormInput> {
  return {
    gps_snap_threshold_km: String(s.gps_snap_threshold_km),
    pickup_default_radius_km: String(s.pickup_default_radius_km),
    pickup_city_cap_km: String(s.pickup_city_cap_km),
    weight_distance: String(s.weight_distance),
    weight_rating: String(s.weight_rating),
    weight_reliability: String(s.weight_reliability),
    rating_prior: String(s.rating_prior),
    rating_smoothing_m: String(s.rating_smoothing_m),
    reliability_prior: String(s.reliability_prior),
    reliability_smoothing_m: String(s.reliability_smoothing_m),
    default_commission_rate_bps: String(s.default_commission_rate_bps),
    default_platform_fee_pkr: String(s.default_platform_fee_pkr),
    cod_new_user_cap_pkr: String(s.cod_new_user_cap_pkr ?? "2000.00"),
    cod_trusted_cap_pkr: String(s.cod_trusted_cap_pkr ?? "10000.00"),
    cod_watchlist_cap_pkr: String(s.cod_watchlist_cap_pkr ?? "1500.00"),
    cod_trusted_min_orders: String(s.cod_trusted_min_orders ?? 2),
    cod_pickup_only_strikes: String(s.cod_pickup_only_strikes ?? 2),
    cod_auto_restrict_strikes: String(s.cod_auto_restrict_strikes ?? 3),
    cod_auto_restrict_days: String(s.cod_auto_restrict_days ?? 7),
    reason: "",
  };
}

export function PlatformSettingsPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";

  const [initial, setInitial] = useState<PlatformSettings | null>(null);
  const [form, setForm] = useState<Required<PlatformSettingsFormInput> | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown>(null);

  const [validationError, setValidationError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<unknown>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const res = await getPlatformSettings(token);
      setInitial(res);
      setForm(toFormState(res));
    } catch (err) {
      setLoadError(err);
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const setField = (key: keyof Required<PlatformSettingsFormInput>, value: string) => {
    setForm((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const wDist = Number(form?.weight_distance ?? 0);
  const wRat = Number(form?.weight_rating ?? 0);
  const wRel = Number(form?.weight_reliability ?? 0);
  const weightSumFinite =
    Number.isFinite(wDist) && Number.isFinite(wRat) && Number.isFinite(wRel);
  const weightSum = weightSumFinite ? wDist + wRat + wRel : NaN;
  const weightSumValid = weightSumFinite && Math.abs(weightSum - 1.0) <= 0.001;

  const pickupStrikesNum = Number(form?.cod_pickup_only_strikes ?? 2);
  const autoRestrictStrikesNum = Number(form?.cod_auto_restrict_strikes ?? 3);
  const autoRestrictDaysNum = Number(form?.cod_auto_restrict_days ?? 7);
  const codRulesValid =
    Number.isInteger(pickupStrikesNum) &&
    pickupStrikesNum >= 1 &&
    Number.isInteger(autoRestrictStrikesNum) &&
    autoRestrictStrikesNum >= pickupStrikesNum &&
    Number.isInteger(autoRestrictDaysNum) &&
    autoRestrictDaysNum >= 1 &&
    autoRestrictDaysNum <= 14;

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!form) return;
    setSaveError(null);
    setSavedNotice(null);

    const checked = validatePlatformSettings(form, initial);
    if (!checked.ok) {
      setValidationError(checked.error);
      return;
    }
    setValidationError(null);
    setSaving(true);
    try {
      const updated = await updatePlatformSettings(token, { body: checked.value });
      setInitial(updated);
      setForm(toFormState(updated));
      setSavedNotice(`Platform settings updated at ${updated.updated_at}.`);
    } catch (err) {
      setSaveError(err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Platform Settings</h1>
        <p className="page-description">
          App-wide operational rules such as order timeouts and fees. Daily vegetable prices are
          updated by each seller, not here.
        </p>
      </div>

      <ErrorBanner error={loadError} />
      {loading && <Loading label="Loading platform settings…" />}

      {!loading && form && (
        <div className="card">
          <ErrorBanner error={saveError} />
          <ValidationBanner message={validationError} />
          {savedNotice && (
            <div className="alert alert-success" role="status">
              {savedNotice}
            </div>
          )}

          <form onSubmit={(e) => void handleSubmit(e)} noValidate>
            <h2 style={{ marginTop: 0 }}>Geography &amp; Pickup</h2>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="ps-gps-snap">
                  GPS snap threshold (km)
                </label>
                <input
                  id="ps-gps-snap"
                  className="form-input"
                  value={form.gps_snap_threshold_km}
                  onChange={(e) => setField("gps_snap_threshold_km", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-pickup-default">
                  Pickup default radius (km)
                </label>
                <input
                  id="ps-pickup-default"
                  className="form-input"
                  value={form.pickup_default_radius_km}
                  onChange={(e) => setField("pickup_default_radius_km", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-pickup-cap">
                  Pickup city cap (km)
                </label>
                <input
                  id="ps-pickup-cap"
                  className="form-input"
                  value={form.pickup_city_cap_km}
                  onChange={(e) => setField("pickup_city_cap_km", e.target.value)}
                />
              </div>
            </div>

            <h2>Ranking Weights &amp; Priors</h2>
            <div
              className={`alert ${weightSumValid ? "alert-success" : "alert-warning"}`}
              role="status"
            >
              Weight sum:{" "}
              <strong>{Number.isFinite(weightSum) ? weightSum.toFixed(3) : "Invalid"}</strong> (must
              equal 1.000 ± 0.001)
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="ps-weight-distance">
                  Weight distance
                </label>
                <input
                  id="ps-weight-distance"
                  className="form-input"
                  value={form.weight_distance}
                  onChange={(e) => setField("weight_distance", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-weight-rating">
                  Weight rating
                </label>
                <input
                  id="ps-weight-rating"
                  className="form-input"
                  value={form.weight_rating}
                  onChange={(e) => setField("weight_rating", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-weight-reliability">
                  Weight reliability
                </label>
                <input
                  id="ps-weight-reliability"
                  className="form-input"
                  value={form.weight_reliability}
                  onChange={(e) => setField("weight_reliability", e.target.value)}
                />
              </div>
            </div>

            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="ps-rating-prior">
                  Rating prior (0–5)
                </label>
                <input
                  id="ps-rating-prior"
                  className="form-input"
                  value={form.rating_prior}
                  onChange={(e) => setField("rating_prior", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-rating-smoothing">
                  Rating smoothing (m)
                </label>
                <input
                  id="ps-rating-smoothing"
                  className="form-input"
                  value={form.rating_smoothing_m}
                  onChange={(e) => setField("rating_smoothing_m", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-reliability-prior">
                  Reliability prior (0–1)
                </label>
                <input
                  id="ps-reliability-prior"
                  className="form-input"
                  value={form.reliability_prior}
                  onChange={(e) => setField("reliability_prior", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-reliability-smoothing">
                  Reliability smoothing (m)
                </label>
                <input
                  id="ps-reliability-smoothing"
                  className="form-input"
                  value={form.reliability_smoothing_m}
                  onChange={(e) => setField("reliability_smoothing_m", e.target.value)}
                />
              </div>
            </div>

            <h2>Fees &amp; Commission</h2>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="ps-commission-bps">
                  Default commission rate (bps)
                </label>
                <input
                  id="ps-commission-bps"
                  className="form-input"
                  value={form.default_commission_rate_bps}
                  onChange={(e) => setField("default_commission_rate_bps", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-platform-fee">
                  Default platform fee (PKR)
                </label>
                <input
                  id="ps-platform-fee"
                  className="form-input"
                  value={form.default_platform_fee_pkr}
                  onChange={(e) => setField("default_platform_fee_pkr", e.target.value)}
                />
              </div>
            </div>

            <h2>Smart COD Trust &amp; Strike Rules</h2>
            {!codRulesValid && (
              <div className="alert alert-warning" role="status">
                Auto-restrict strikes must be &ge; pickup-only strikes (both &ge; 1), and
                auto-restrict duration must be between 1 and 14 days.
              </div>
            )}
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="ps-cod-new-cap">
                  New buyer COD cap (PKR)
                </label>
                <input
                  id="ps-cod-new-cap"
                  className="form-input"
                  value={form.cod_new_user_cap_pkr}
                  onChange={(e) => setField("cod_new_user_cap_pkr", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-cod-trusted-cap">
                  Trusted buyer COD cap (PKR)
                </label>
                <input
                  id="ps-cod-trusted-cap"
                  className="form-input"
                  value={form.cod_trusted_cap_pkr}
                  onChange={(e) => setField("cod_trusted_cap_pkr", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-cod-watchlist-cap">
                  Watchlist / Pickup-Only COD cap (PKR)
                </label>
                <input
                  id="ps-cod-watchlist-cap"
                  className="form-input"
                  value={form.cod_watchlist_cap_pkr}
                  onChange={(e) => setField("cod_watchlist_cap_pkr", e.target.value)}
                />
              </div>
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="ps-cod-trusted-min">
                  Trusted buyer min completed orders
                </label>
                <input
                  id="ps-cod-trusted-min"
                  className="form-input"
                  value={form.cod_trusted_min_orders}
                  onChange={(e) => setField("cod_trusted_min_orders", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-cod-pickup-strikes">
                  Pickup-only strike threshold (30d)
                </label>
                <input
                  id="ps-cod-pickup-strikes"
                  className="form-input"
                  value={form.cod_pickup_only_strikes}
                  onChange={(e) => setField("cod_pickup_only_strikes", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-cod-restrict-strikes">
                  Auto-restrict strike threshold (30d)
                </label>
                <input
                  id="ps-cod-restrict-strikes"
                  className="form-input"
                  value={form.cod_auto_restrict_strikes}
                  onChange={(e) => setField("cod_auto_restrict_strikes", e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="ps-cod-restrict-days">
                  Auto-restrict duration (1–14 days)
                </label>
                <input
                  id="ps-cod-restrict-days"
                  className="form-input"
                  value={form.cod_auto_restrict_days}
                  onChange={(e) => setField("cod_auto_restrict_days", e.target.value)}
                />
              </div>
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="ps-reason">
                Change reason (optional)
              </label>
              <textarea
                id="ps-reason"
                className="form-input"
                rows={2}
                maxLength={MAX_REASON_LENGTH}
                value={form.reason}
                onChange={(e) => setField("reason", e.target.value)}
              />
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={saving || !weightSumValid}
            >
              Save platform settings
            </button>
          </form>
        </div>
      )}
    </section>
  );
}
