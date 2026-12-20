import { useCallback, useEffect, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { Empty, ErrorBanner, Loading, StatusBadge, ValidationBanner } from "../components/ui";
import {
  createArea,
  createCity,
  createMarketplaceCategory,
  listCities,
  listCityAreas,
  updateArea,
  updateCity,
  updateMarketplaceCategory,
} from "../lib/adminApi";
import { validateAreaForm, validateCategoryForm, validateCityForm } from "../lib/validation";
import type {
  AdminAreaCreateBody,
  AdminAreaUpdateBody,
  AdminCityCreateBody,
  AdminCityUpdateBody,
  AdminMarketplaceCategoryCreateBody,
  AdminMarketplaceCategoryResult,
  AdminMarketplaceCategoryUpdateBody,
  AreaItem,
  CityItem,
} from "../types/admin";

type TabKey = "cities" | "areas" | "categories";

export function TaxonomyPage() {
  const { session } = useAuth();
  const token = session?.access_token ?? "";
  const [tab, setTab] = useState<TabKey>("cities");

  // Shared cities list
  const [cities, setCities] = useState<CityItem[]>([]);
  const [citiesLoading, setCitiesLoading] = useState(true);
  const [citiesError, setCitiesError] = useState<unknown>(null);

  const loadCities = useCallback(async () => {
    setCitiesLoading(true);
    setCitiesError(null);
    try {
      const res = await listCities(token);
      setCities(res.items);
    } catch (err) {
      setCitiesError(err);
    } finally {
      setCitiesLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadCities();
  }, [loadCities]);

  return (
    <section>
      <div className="page-header">
        <h1 className="page-title">Cities / Areas / Categories</h1>
        <p className="page-description">
          Manage the supported cities, neighborhood delivery areas, and main product categories
          shown across the app.
        </p>
      </div>

      <div className="toolbar" role="tablist" aria-label="Taxonomy sections" style={{ marginBottom: 16 }}>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "cities"}
          className={`btn ${tab === "cities" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("cities")}
        >
          Cities
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "areas"}
          className={`btn ${tab === "areas" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("areas")}
        >
          Areas
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "categories"}
          className={`btn ${tab === "categories" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("categories")}
        >
          Marketplace Categories
        </button>
      </div>

      {tab === "cities" && (
        <CitiesTab
          token={token}
          cities={cities}
          loading={citiesLoading}
          loadError={citiesError}
          reloadCities={loadCities}
        />
      )}
      {tab === "areas" && <AreasTab token={token} cities={cities} />}
      {tab === "categories" && <CategoriesTab token={token} />}
    </section>
  );
}

function CitiesTab({
  token,
  cities,
  loading,
  loadError,
  reloadCities,
}: {
  token: string;
  cities: CityItem[];
  loading: boolean;
  loadError: unknown;
  reloadCities: () => Promise<void>;
}) {
  // Create
  const [slug, setSlug] = useState("");
  const [nameEn, setNameEn] = useState("");
  const [nameUr, setNameUr] = useState("");
  const [timezone, setTimezone] = useState("Asia/Karachi");
  const [centerLat, setCenterLat] = useState("");
  const [centerLng, setCenterLng] = useState("");
  const [isActive, setIsActive] = useState(false);
  const [cValErr, setCValErr] = useState<string | null>(null);
  const [cErr, setCErr] = useState<unknown>(null);
  const [cNotice, setCNotice] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  // Update
  const [editId, setEditId] = useState("");
  const [uNameEn, setUNameEn] = useState("");
  const [uNameUr, setUNameUr] = useState("");
  const [uTimezone, setUTimezone] = useState("");
  const [uLat, setULat] = useState("");
  const [uLng, setULng] = useState("");
  const [uActive, setUActive] = useState<"" | "true" | "false">("");
  const [uValErr, setUValErr] = useState<string | null>(null);
  const [uErr, setUErr] = useState<unknown>(null);
  const [uNotice, setUNotice] = useState<string | null>(null);
  const [updating, setUpdating] = useState(false);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    setCErr(null);
    setCNotice(null);
    const checked = validateCityForm({
      mode: "create",
      slug,
      nameEn,
      nameUr,
      timezone,
      centerLat,
      centerLng,
      isActive,
    });
    if (!checked.ok) {
      setCValErr(checked.error);
      return;
    }
    setCValErr(null);
    setCreating(true);
    try {
      const res = await createCity(token, { body: checked.value as AdminCityCreateBody });
      setCNotice(`City created: ${res.name_en} (${res.id}). Audit: ${res.audit_log_id}`);
      setSlug("");
      setNameEn("");
      setNameUr("");
      setCenterLat("");
      setCenterLng("");
      await reloadCities();
    } catch (err) {
      setCErr(err);
    } finally {
      setCreating(false);
    }
  };

  const handleUpdate = async (event: React.FormEvent) => {
    event.preventDefault();
    setUErr(null);
    setUNotice(null);
    const checked = validateCityForm({
      mode: "update",
      cityId: editId,
      nameEn: uNameEn,
      nameUr: uNameUr,
      timezone: uTimezone,
      centerLat: uLat,
      centerLng: uLng,
      isActive: uActive === "" ? undefined : uActive === "true",
    });
    if (!checked.ok) {
      setUValErr(checked.error);
      return;
    }
    setUValErr(null);
    setUpdating(true);
    try {
      const payload = checked.value as { cityId: string; body: AdminCityUpdateBody };
      const res = await updateCity(token, payload);
      setUNotice(`City updated: ${res.name_en} (${res.id}). Audit: ${res.audit_log_id}`);
      await reloadCities();
    } catch (err) {
      setUErr(err);
    } finally {
      setUpdating(false);
    }
  };

  return (
    <div>
      <div className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ marginTop: 0 }}>Active Cities</h2>
        <ErrorBanner error={loadError} />
        {loading && <Loading label="Loading cities…" />}
        {!loading && cities.length === 0 && <Empty>No active cities found.</Empty>}
        {!loading && cities.length > 0 && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Slug</th>
                  <th>Name (EN)</th>
                  <th>Name (UR)</th>
                  <th>Timezone</th>
                  <th>Coords</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {cities.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <code>{c.slug}</code>
                    </td>
                    <td>{c.name_en}</td>
                    <td>{c.name_ur}</td>
                    <td>{c.timezone}</td>
                    <td>
                      {c.center_lat}, {c.center_lng}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => {
                          setEditId(c.id);
                          setUNameEn(c.name_en);
                          setUNameUr(c.name_ur);
                          setUTimezone(c.timezone);
                          setULat(String(c.center_lat));
                          setULng(String(c.center_lng));
                          setUActive("true");
                        }}
                      >
                        Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="split-grid">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Create City</h2>
          <ErrorBanner error={cErr} />
          <ValidationBanner message={cValErr} />
          {cNotice && (
            <div className="alert alert-success" role="status">
              {cNotice}
            </div>
          )}
          <form onSubmit={(e) => void handleCreate(e)} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="city-create-slug">
                Slug
              </label>
              <input
                id="city-create-slug"
                className="form-input"
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="lahore"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="city-create-name-en">
                Name (EN)
              </label>
              <input
                id="city-create-name-en"
                className="form-input"
                value={nameEn}
                onChange={(e) => setNameEn(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="city-create-name-ur">
                Name (UR)
              </label>
              <input
                id="city-create-name-ur"
                className="form-input"
                value={nameUr}
                onChange={(e) => setNameUr(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="city-create-tz">
                Timezone
              </label>
              <input
                id="city-create-tz"
                className="form-input"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              />
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="city-create-lat">
                  Center latitude
                </label>
                <input
                  id="city-create-lat"
                  className="form-input"
                  value={centerLat}
                  onChange={(e) => setCenterLat(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="city-create-lng">
                  Center longitude
                </label>
                <input
                  id="city-create-lng"
                  className="form-input"
                  value={centerLng}
                  onChange={(e) => setCenterLng(e.target.value)}
                />
              </div>
            </div>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <input
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
              />
              Active immediately
            </label>
            <div>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                Create city
              </button>
            </div>
          </form>
        </div>

        <div className="card">
          <h2 style={{ marginTop: 0 }}>Update City</h2>
          <ErrorBanner error={uErr} />
          <ValidationBanner message={uValErr} />
          {uNotice && (
            <div className="alert alert-success" role="status">
              {uNotice}
            </div>
          )}
          <form onSubmit={(e) => void handleUpdate(e)} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="city-update-id">
                City ID (UUID — paste for inactive cities)
              </label>
              <input
                id="city-update-id"
                className="form-input"
                value={editId}
                onChange={(e) => setEditId(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="city-update-name-en">
                Name (EN)
              </label>
              <input
                id="city-update-name-en"
                className="form-input"
                value={uNameEn}
                onChange={(e) => setUNameEn(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="city-update-name-ur">
                Name (UR)
              </label>
              <input
                id="city-update-name-ur"
                className="form-input"
                value={uNameUr}
                onChange={(e) => setUNameUr(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="city-update-tz">
                Timezone
              </label>
              <input
                id="city-update-tz"
                className="form-input"
                value={uTimezone}
                onChange={(e) => setUTimezone(e.target.value)}
              />
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="city-update-lat">
                  Center latitude
                </label>
                <input
                  id="city-update-lat"
                  className="form-input"
                  value={uLat}
                  onChange={(e) => setULat(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="city-update-lng">
                  Center longitude
                </label>
                <input
                  id="city-update-lng"
                  className="form-input"
                  value={uLng}
                  onChange={(e) => setULng(e.target.value)}
                />
              </div>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="city-update-active">
                Active status
              </label>
              <select
                id="city-update-active"
                className="form-input"
                value={uActive}
                onChange={(e) => setUActive(e.target.value as "" | "true" | "false")}
              >
                <option value="">No change</option>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary" disabled={updating}>
              Update city
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function AreasTab({ token, cities }: { token: string; cities: CityItem[] }) {
  const [selectedCityId, setSelectedCityId] = useState("");
  const [areas, setAreas] = useState<AreaItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);

  // Create
  const [cCityId, setCCityId] = useState("");
  const [cNameEn, setCNameEn] = useState("");
  const [cNameUr, setCNameUr] = useState("");
  const [cLat, setCLat] = useState("");
  const [cLng, setCLng] = useState("");
  const [cActive, setCActive] = useState(true);
  const [cValErr, setCValErr] = useState<string | null>(null);
  const [cErr, setCErr] = useState<unknown>(null);
  const [cNotice, setCNotice] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  // Update
  const [editId, setEditId] = useState("");
  const [uNameEn, setUNameEn] = useState("");
  const [uNameUr, setUNameUr] = useState("");
  const [uLat, setULat] = useState("");
  const [uLng, setULng] = useState("");
  const [uActive, setUActive] = useState<"" | "true" | "false">("");
  const [uValErr, setUValErr] = useState<string | null>(null);
  const [uErr, setUErr] = useState<unknown>(null);
  const [uNotice, setUNotice] = useState<string | null>(null);
  const [updating, setUpdating] = useState(false);

  useEffect(() => {
    if (!selectedCityId && cities.length > 0) {
      setSelectedCityId(cities[0].id);
      setCCityId(cities[0].id);
    }
  }, [cities, selectedCityId]);

  const loadAreas = useCallback(
    async (cityId: string) => {
      if (!cityId) {
        setAreas([]);
        return;
      }
      setLoading(true);
      setLoadError(null);
      try {
        const res = await listCityAreas({ cityId }, token);
        setAreas(res.items);
      } catch (err) {
        setLoadError(err);
      } finally {
        setLoading(false);
      }
    },
    [token],
  );

  useEffect(() => {
    void loadAreas(selectedCityId);
  }, [selectedCityId, loadAreas]);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    setCErr(null);
    setCNotice(null);
    const checked = validateAreaForm({
      mode: "create",
      cityId: cCityId,
      nameEn: cNameEn,
      nameUr: cNameUr,
      centroidLat: cLat,
      centroidLng: cLng,
      isActive: cActive,
    });
    if (!checked.ok) {
      setCValErr(checked.error);
      return;
    }
    setCValErr(null);
    setCreating(true);
    try {
      const res = await createArea(token, { body: checked.value as AdminAreaCreateBody });
      setCNotice(`Area created: ${res.name_en} (${res.id}). Audit: ${res.audit_log_id}`);
      setCNameEn("");
      setCNameUr("");
      setCLat("");
      setCLng("");
      if (res.city_id === selectedCityId) {
        await loadAreas(selectedCityId);
      }
    } catch (err) {
      setCErr(err);
    } finally {
      setCreating(false);
    }
  };

  const handleUpdate = async (event: React.FormEvent) => {
    event.preventDefault();
    setUErr(null);
    setUNotice(null);
    const checked = validateAreaForm({
      mode: "update",
      areaId: editId,
      nameEn: uNameEn,
      nameUr: uNameUr,
      centroidLat: uLat,
      centroidLng: uLng,
      isActive: uActive === "" ? undefined : uActive === "true",
    });
    if (!checked.ok) {
      setUValErr(checked.error);
      return;
    }
    setUValErr(null);
    setUpdating(true);
    try {
      const payload = checked.value as { areaId: string; body: AdminAreaUpdateBody };
      const res = await updateArea(token, payload);
      setUNotice(`Area updated: ${res.name_en} (${res.id}). Audit: ${res.audit_log_id}`);
      if (res.city_id === selectedCityId) {
        await loadAreas(selectedCityId);
      }
    } catch (err) {
      setUErr(err);
    } finally {
      setUpdating(false);
    }
  };

  return (
    <div>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="toolbar" style={{ justifyContent: "space-between", alignItems: "center" }}>
          <h2 style={{ margin: 0 }}>City Areas</h2>
          <div className="form-group" style={{ marginBottom: 0, minWidth: 220 }}>
            <label className="form-label" htmlFor="area-city-filter">
              City
            </label>
            <select
              id="area-city-filter"
              className="form-input"
              value={selectedCityId}
              onChange={(e) => {
                setSelectedCityId(e.target.value);
                setCCityId(e.target.value);
              }}
            >
              <option value="">Select city…</option>
              {cities.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name_en}
                </option>
              ))}
            </select>
          </div>
        </div>
        <ErrorBanner error={loadError} />
        {loading && <Loading label="Loading areas…" />}
        {!loading && selectedCityId && areas.length === 0 && (
          <Empty>No active areas found for this city.</Empty>
        )}
        {!loading && areas.length > 0 && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Name (EN)</th>
                  <th>Name (UR)</th>
                  <th>Centroid</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {areas.map((a) => (
                  <tr key={a.id}>
                    <td>{a.name_en}</td>
                    <td>{a.name_ur}</td>
                    <td>
                      {a.centroid_lat}, {a.centroid_lng}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => {
                          setEditId(a.id);
                          setUNameEn(a.name_en);
                          setUNameUr(a.name_ur);
                          setULat(String(a.centroid_lat));
                          setULng(String(a.centroid_lng));
                          setUActive("true");
                        }}
                      >
                        Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="split-grid">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Create Area</h2>
          <ErrorBanner error={cErr} />
          <ValidationBanner message={cValErr} />
          {cNotice && (
            <div className="alert alert-success" role="status">
              {cNotice}
            </div>
          )}
          <form onSubmit={(e) => void handleCreate(e)} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="area-create-city-id">
                City ID
              </label>
              <input
                id="area-create-city-id"
                className="form-input"
                value={cCityId}
                onChange={(e) => setCCityId(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="area-create-name-en">
                Name (EN)
              </label>
              <input
                id="area-create-name-en"
                className="form-input"
                value={cNameEn}
                onChange={(e) => setCNameEn(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="area-create-name-ur">
                Name (UR)
              </label>
              <input
                id="area-create-name-ur"
                className="form-input"
                value={cNameUr}
                onChange={(e) => setCNameUr(e.target.value)}
              />
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="area-create-lat">
                  Centroid latitude
                </label>
                <input
                  id="area-create-lat"
                  className="form-input"
                  value={cLat}
                  onChange={(e) => setCLat(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="area-create-lng">
                  Centroid longitude
                </label>
                <input
                  id="area-create-lng"
                  className="form-input"
                  value={cLng}
                  onChange={(e) => setCLng(e.target.value)}
                />
              </div>
            </div>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <input
                type="checkbox"
                checked={cActive}
                onChange={(e) => setCActive(e.target.checked)}
              />
              Active immediately
            </label>
            <div>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                Create area
              </button>
            </div>
          </form>
        </div>

        <div className="card">
          <h2 style={{ marginTop: 0 }}>Update Area</h2>
          <ErrorBanner error={uErr} />
          <ValidationBanner message={uValErr} />
          {uNotice && (
            <div className="alert alert-success" role="status">
              {uNotice}
            </div>
          )}
          <form onSubmit={(e) => void handleUpdate(e)} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="area-update-id">
                Area ID (UUID)
              </label>
              <input
                id="area-update-id"
                className="form-input"
                value={editId}
                onChange={(e) => setEditId(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="area-update-name-en">
                Name (EN)
              </label>
              <input
                id="area-update-name-en"
                className="form-input"
                value={uNameEn}
                onChange={(e) => setUNameEn(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="area-update-name-ur">
                Name (UR)
              </label>
              <input
                id="area-update-name-ur"
                className="form-input"
                value={uNameUr}
                onChange={(e) => setUNameUr(e.target.value)}
              />
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="area-update-lat">
                  Centroid latitude
                </label>
                <input
                  id="area-update-lat"
                  className="form-input"
                  value={uLat}
                  onChange={(e) => setULat(e.target.value)}
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="area-update-lng">
                  Centroid longitude
                </label>
                <input
                  id="area-update-lng"
                  className="form-input"
                  value={uLng}
                  onChange={(e) => setULng(e.target.value)}
                />
              </div>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="area-update-active">
                Active status
              </label>
              <select
                id="area-update-active"
                className="form-input"
                value={uActive}
                onChange={(e) => setUActive(e.target.value as "" | "true" | "false")}
              >
                <option value="">No change</option>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary" disabled={updating}>
              Update area
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}

function CategoriesTab({ token }: { token: string }) {
  const [sessionCategories, setSessionCategories] = useState<AdminMarketplaceCategoryResult[]>([]);

  // Create
  const [cParentId, setCParentId] = useState("");
  const [cSlug, setCSlug] = useState("");
  const [cNameEn, setCNameEn] = useState("");
  const [cNameUr, setCNameUr] = useState("");
  const [cOrder, setCOrder] = useState("0");
  const [cActive, setCActive] = useState(true);
  const [cValErr, setCValErr] = useState<string | null>(null);
  const [cErr, setCErr] = useState<unknown>(null);
  const [cNotice, setCNotice] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  // Update
  const [editId, setEditId] = useState("");
  const [uParentId, setUParentId] = useState("");
  const [uNameEn, setUNameEn] = useState("");
  const [uNameUr, setUNameUr] = useState("");
  const [uOrder, setUOrder] = useState("");
  const [uActive, setUActive] = useState<"" | "true" | "false">("");
  const [uValErr, setUValErr] = useState<string | null>(null);
  const [uErr, setUErr] = useState<unknown>(null);
  const [uNotice, setUNotice] = useState<string | null>(null);
  const [updating, setUpdating] = useState(false);

  const upsertSession = (item: AdminMarketplaceCategoryResult) => {
    setSessionCategories((prev) => {
      const idx = prev.findIndex((x) => x.id === item.id);
      if (idx === -1) return [item, ...prev];
      const next = [...prev];
      next[idx] = item;
      return next;
    });
  };

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    setCErr(null);
    setCNotice(null);
    const checked = validateCategoryForm({
      mode: "create",
      parentId: cParentId,
      slug: cSlug,
      nameEn: cNameEn,
      nameUr: cNameUr,
      displayOrder: cOrder,
      isActive: cActive,
    });
    if (!checked.ok) {
      setCValErr(checked.error);
      return;
    }
    setCValErr(null);
    setCreating(true);
    try {
      const res = await createMarketplaceCategory(token, {
        body: checked.value as AdminMarketplaceCategoryCreateBody,
      });
      upsertSession(res);
      setCNotice(`Category created: ${res.name_en} (${res.id}). Audit: ${res.audit_log_id}`);
      setCParentId("");
      setCSlug("");
      setCNameEn("");
      setCNameUr("");
      setCOrder("0");
    } catch (err) {
      setCErr(err);
    } finally {
      setCreating(false);
    }
  };

  const handleUpdate = async (event: React.FormEvent) => {
    event.preventDefault();
    setUErr(null);
    setUNotice(null);
    const checked = validateCategoryForm({
      mode: "update",
      categoryId: editId,
      parentId: uParentId,
      nameEn: uNameEn,
      nameUr: uNameUr,
      displayOrder: uOrder,
      isActive: uActive === "" ? undefined : uActive === "true",
    });
    if (!checked.ok) {
      setUValErr(checked.error);
      return;
    }
    setUValErr(null);
    setUpdating(true);
    try {
      const payload = checked.value as {
        categoryId: string;
        body: AdminMarketplaceCategoryUpdateBody;
      };
      const res = await updateMarketplaceCategory(token, payload);
      upsertSession(res);
      setUNotice(`Category updated: ${res.name_en} (${res.id}). Audit: ${res.audit_log_id}`);
    } catch (err) {
      setUErr(err);
    } finally {
      setUpdating(false);
    }
  };

  return (
    <div>
      {sessionCategories.length > 0 && (
        <div className="card" style={{ marginBottom: 16 }}>
          <h2 style={{ marginTop: 0 }}>Categories Created/Updated This Session</h2>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Slug</th>
                  <th>Name (EN)</th>
                  <th>Name (UR)</th>
                  <th>Order</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {sessionCategories.map((cat) => (
                  <tr key={cat.id}>
                    <td>
                      <code>{cat.slug}</code>
                    </td>
                    <td>{cat.name_en}</td>
                    <td>{cat.name_ur}</td>
                    <td>{cat.display_order}</td>
                    <td>
                      <StatusBadge status={cat.is_active ? "ACTIVE" : "INACTIVE"} />
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => {
                          setEditId(cat.id);
                          setUParentId(cat.parent_id ?? "");
                          setUNameEn(cat.name_en);
                          setUNameUr(cat.name_ur);
                          setUOrder(String(cat.display_order));
                          setUActive(cat.is_active ? "true" : "false");
                        }}
                      >
                        Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="split-grid">
        <div className="card">
          <h2 style={{ marginTop: 0 }}>Create Marketplace Category</h2>
          <ErrorBanner error={cErr} />
          <ValidationBanner message={cValErr} />
          {cNotice && (
            <div className="alert alert-success" role="status">
              {cNotice}
            </div>
          )}
          <form onSubmit={(e) => void handleCreate(e)} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="cat-create-slug">
                Slug
              </label>
              <input
                id="cat-create-slug"
                className="form-input"
                value={cSlug}
                onChange={(e) => setCSlug(e.target.value)}
                placeholder="leafy-greens"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="cat-create-name-en">
                Name (EN)
              </label>
              <input
                id="cat-create-name-en"
                className="form-input"
                value={cNameEn}
                onChange={(e) => setCNameEn(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="cat-create-name-ur">
                Name (UR)
              </label>
              <input
                id="cat-create-name-ur"
                className="form-input"
                value={cNameUr}
                onChange={(e) => setCNameUr(e.target.value)}
              />
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="cat-create-parent-id">
                  Parent Category ID (optional)
                </label>
                <input
                  id="cat-create-parent-id"
                  className="form-input"
                  value={cParentId}
                  onChange={(e) => setCParentId(e.target.value)}
                  placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="cat-create-order">
                  Display order
                </label>
                <input
                  id="cat-create-order"
                  className="form-input"
                  value={cOrder}
                  onChange={(e) => setCOrder(e.target.value)}
                />
              </div>
            </div>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <input
                type="checkbox"
                checked={cActive}
                onChange={(e) => setCActive(e.target.checked)}
              />
              Active immediately
            </label>
            <div>
              <button type="submit" className="btn btn-primary" disabled={creating}>
                Create category
              </button>
            </div>
          </form>
        </div>

        <div className="card">
          <h2 style={{ marginTop: 0 }}>Update Marketplace Category</h2>
          <ErrorBanner error={uErr} />
          <ValidationBanner message={uValErr} />
          {uNotice && (
            <div className="alert alert-success" role="status">
              {uNotice}
            </div>
          )}
          <form onSubmit={(e) => void handleUpdate(e)} noValidate>
            <div className="form-group">
              <label className="form-label" htmlFor="cat-update-id">
                Category ID (UUID)
              </label>
              <input
                id="cat-update-id"
                className="form-input"
                value={editId}
                onChange={(e) => setEditId(e.target.value)}
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="cat-update-name-en">
                Name (EN)
              </label>
              <input
                id="cat-update-name-en"
                className="form-input"
                value={uNameEn}
                onChange={(e) => setUNameEn(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="cat-update-name-ur">
                Name (UR)
              </label>
              <input
                id="cat-update-name-ur"
                className="form-input"
                value={uNameUr}
                onChange={(e) => setUNameUr(e.target.value)}
              />
            </div>
            <div className="split-grid">
              <div className="form-group">
                <label className="form-label" htmlFor="cat-update-parent-id">
                  Parent Category ID (optional)
                </label>
                <input
                  id="cat-update-parent-id"
                  className="form-input"
                  value={uParentId}
                  onChange={(e) => setUParentId(e.target.value)}
                  placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                />
              </div>
              <div className="form-group">
                <label className="form-label" htmlFor="cat-update-order">
                  Display order
                </label>
                <input
                  id="cat-update-order"
                  className="form-input"
                  value={uOrder}
                  onChange={(e) => setUOrder(e.target.value)}
                />
              </div>
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="cat-update-active">
                Active status
              </label>
              <select
                id="cat-update-active"
                className="form-input"
                value={uActive}
                onChange={(e) => setUActive(e.target.value as "" | "true" | "false")}
              >
                <option value="">No change</option>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary" disabled={updating}>
              Update category
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
