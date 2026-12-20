"use client";
import { useEffect, useState } from "react";
import RouteGeometry, { readLine } from "./route-geometry";
import { api, Lang } from "@transit/web-ui/client";

type Item = {
  id: string;
  name?: string;
  label?: string;
  reference?: string;
  display_name?: string;
  contact?: string;
  verified?: boolean;
  consent?: boolean;
  enabled?: boolean;
  sector?: string;
  notification_channel?: string;
  whatsapp_phone_number_id?: string;
  provisioned?: boolean;
  route_id?: string;
  version?: number;
  route?: string;
  state?: string;
  login?: string;
  public_ref?: string;
  latitude?: number;
  longitude?: number;
};
type Props = { token: string; lang: Lang };
type Fields = Record<string, string>;
function fields(e: React.FormEvent<HTMLFormElement>): Fields {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Fields;
}
function Field({
  name,
  label,
  type = "text",
  required = true,
}: {
  name: string;
  label: string;
  type?: string;
  required?: boolean;
}) {
  return (
    <label className="field">
      {label}
      <input name={name} type={type} required={required} />
    </label>
  );
}
function Select({
  name,
  label,
  items,
}: {
  name: string;
  label: string;
  items: Item[];
}) {
  return (
    <label className="field">
      {label}
      <select name={name} required defaultValue="">
        <option disabled value="">
          —
        </option>
        {items.map((i) => (
          <option key={i.id} value={i.id}>
            {i.display_name ??
              i.contact ??
              i.name ??
              i.route ??
              i.label ??
              i.login ??
              i.reference ??
              i.id}
          </option>
        ))}
      </select>
    </label>
  );
}
function useManage(token: string) {
  const [version, refresh] = useState(0),
    [notice, setNotice] = useState(""),
    [busy, setBusy] = useState(false);
  const headers = { Authorization: "Bearer " + token };
  async function run(action: () => Promise<unknown>, success: string) {
    setNotice("");
    setBusy(true);
    try {
      await action();
      setNotice(success);
      refresh((n) => n + 1);
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const write = (path: string, body: unknown, method = "POST") =>
    api(path, { method, headers, body: JSON.stringify(body) });
  return { version, notice, busy, headers, run, write, setNotice };
}
export function Platform({ token, lang }: Props) {
  const { version, notice, busy, headers, run, write, setNotice } =
    useManage(token);
  const [tenants, setTenants] = useState<Item[]>([]),
    [audit, setAudit] = useState<{ action: string; created_at: string }[]>([]);
  const t = (en: string, ml: string) => (lang === "en" ? en : ml);
  useEffect(() => {
    api<Item[]>("/platform/tenants", { headers })
      .then(setTenants)
      .catch((e) => setNotice(e.message));
  }, [token, version]);
  return (
    <section className="panel">
      <h2>{t("Institutions", "സ്ഥാപനങ്ങൾ")}</h2>
      {tenants.map((i) => (
        <div key={i.id} className="table-row">
          <div>
            <b>{i.name}</b>
            <small style={{ display: "block" }}>
              {i.sector} ·{" "}
              {i.enabled ? t("Active", "സജീവം") : t("Suspended", "നിർത്തി")}
            </small>
            {i.sector === "SCHOOL" && (
              <details>
                <summary>
                  {t("School delivery", "സ്കൂൾ അറിയിപ്പുകൾ")} ·{" "}
                  {i.notification_channel}
                </summary>
                <small>{i.id}</small>
                <form
                  className="login"
                  key={i.whatsapp_phone_number_id}
                  onSubmit={(e) => {
                    const data = fields(e);
                    run(
                      () =>
                        write(
                          "/platform/tenants/" + i.id + "/delivery",
                          {
                            ...data,
                            whatsapp_phone_number_id:
                              data.whatsapp_phone_number_id || null,
                          },
                          "PUT",
                        ),
                      t("Delivery updated", "പുതുക്കി"),
                    );
                  }}
                >
                  <label className="field">
                    {t(
                      "Platform-managed Meta phone number ID",
                      "മെറ്റ ഫോൺ നമ്പർ ഐഡി",
                    )}
                    <input
                      name="whatsapp_phone_number_id"
                      defaultValue={i.whatsapp_phone_number_id ?? ""}
                    />
                  </label>
                  <select
                    aria-label="School delivery"
                    name="notification_channel"
                    defaultValue={i.notification_channel}
                  >
                    <option value="app">
                      {t("Branded app", "സ്കൂൾ ആപ്പ്")}
                    </option>
                    <option value="whatsapp">WhatsApp</option>
                  </select>
                  <small>
                    {t(
                      "Changes close active links and cancel pending school alerts. Switching channels removes paired devices.",
                      "മാറ്റുമ്പോൾ ലിങ്കുകളും അയക്കാനുള്ള അറിയിപ്പുകളും റദ്ദാകും. ചാനൽ മാറ്റിയാൽ ഉപകരണങ്ങൾ വീണ്ടും ബന്ധിപ്പിക്കണം.",
                    )}
                  </small>
                  <button disabled={busy}>
                    {t("Save delivery", "സേവ് ചെയ്യുക")}
                  </button>
                </form>
              </details>
            )}
          </div>
          <button
            className="secondary"
            onClick={() =>
              api<typeof audit>("/platform/tenants/" + i.id + "/audit", {
                headers,
              })
                .then(setAudit)
                .catch((e) => setNotice(e.message))
            }
          >
            {t("Audit", "ഓഡിറ്റ്")}
          </button>
          <button
            className="secondary"
            disabled={busy}
            onClick={() =>
              run(
                () =>
                  write(
                    "/platform/tenants/" + i.id,
                    { enabled: !i.enabled },
                    "PATCH",
                  ),
                t("Status updated", "നില പുതുക്കി"),
              )
            }
          >
            {i.enabled ? t("Suspend", "നിർത്തുക") : t("Enable", "സജീവമാക്കുക")}
          </button>
        </div>
      ))}
      {audit.map((a, i) => (
        <p key={i}>
          <small>{a.created_at}</small> · {a.action}
        </p>
      ))}
      <details>
        <summary>{t("Onboard institution", "സ്ഥാപനം ചേർക്കുക")}</summary>
        <form
          className="login"
          onSubmit={(e) => {
            const f = fields(e);
            run(
              () => write("/platform/tenants", f),
              t("Institution created", "സ്ഥാപനം ചേർത്തു"),
            );
          }}
        >
          <Field
            name="name"
            label={t("Institution name", "സ്ഥാപനത്തിന്റെ പേര്")}
          />
          <label className="field">
            {t("Sector", "വിഭാഗം")}
            <select name="sector">
              <option value="SCHOOL">School</option>
              <option value="PRIVATE_OPERATOR">Private operator</option>
            </select>
          </label>
          <Field
            name="login"
            label={t("Administrator login", "അഡ്മിൻ ലോഗിൻ")}
          />
          <Field
            name="password"
            type="password"
            label={t(
              "Initial password (10+ characters)",
              "ആദ്യ പാസ്‌വേഡ് (10+ അക്ഷരം)",
            )}
          />
          <button className="action" disabled={busy}>
            {t("Create", "ചേർക്കുക")}
          </button>
        </form>
      </details>
      <details>
        <summary>
          {t("Institution subscription", "സ്ഥാപന സബ്സ്ക്രിപ്ഷൻ")}
        </summary>
        <form
          className="login"
          onSubmit={(e) => {
            const { tenant, ...f } = fields(e);
            run(
              () =>
                write(
                  "/platform/tenants/" + tenant + "/subscription",
                  { ...f, budget_minor: f.budget_minor || null },
                  "PUT",
                ),
              t("Plan saved", "പ്ലാൻ സേവ് ചെയ്തു"),
            );
          }}
        >
          <Select
            name="tenant"
            label={t("Institution", "സ്ഥാപനം")}
            items={tenants}
          />
          <Field name="plan_name" label={t("Plan", "പ്ലാൻ")} />
          <Field
            name="vehicle_fee_minor"
            label={t(
              "Monthly fee per vehicle (paise)",
              "വാഹനത്തിന്റെ ഫീസ് (പൈസ)",
            )}
            type="number"
          />
          <Field
            name="budget_minor"
            required={false}
            label={t("Messaging budget (paise)", "സന്ദേശ ബജറ്റ് (പൈസ)")}
            type="number"
          />
          <Field
            name="included_units"
            label={t("Included messages", "ഉൾപ്പെടുത്തിയ സന്ദേശങ്ങൾ")}
            type="number"
          />
          <Field
            name="period_start"
            label={t("Period start", "ആരംഭം")}
            type="date"
          />
          <Field
            name="period_end"
            label={t("Period end", "അവസാനം")}
            type="date"
          />
          <button className="action" disabled={busy}>
            {t("Save plan", "പ്ലാൻ സേവ് ചെയ്യുക")}
          </button>
        </form>
      </details>
      <details>
        <summary>
          {t(
            "Reconcile provider statement",
            "ദാതാവിന്റെ കണക്ക് രേഖപ്പെടുത്തുക",
          )}
        </summary>
        <form
          className="login"
          onSubmit={(e) => {
            const { tenant, ...data } = fields(e);
            run(
              () => write("/platform/tenants/" + tenant + "/reconcile", data),
              t("Statement saved", "കണക്ക് സേവ് ചെയ്തു"),
            );
          }}
        >
          <Select
            name="tenant"
            label={t("Institution", "സ്ഥാപനം")}
            items={tenants}
          />
          <Field
            name="reference"
            label={t("Statement reference", "കണക്ക് നമ്പർ")}
          />
          <Field
            name="units"
            type="number"
            label={t("Messages", "സന്ദേശങ്ങൾ")}
          />
          <Field
            name="cost_minor"
            type="number"
            label={t("Amount (paise)", "തുക (പൈസ)")}
          />
          <Field
            name="period_start"
            type="date"
            label={t("Period start", "ആരംഭം")}
          />
          <Field
            name="period_end"
            type="date"
            label={t("Period end", "അവസാനം")}
          />
          <button className="action" disabled={busy}>
            {t("Save statement", "സേവ് ചെയ്യുക")}
          </button>
        </form>
      </details>
      <StopForm target="/platform/stops" write={write} run={run} lang={lang} />
      <p role="status">{notice}</p>
    </section>
  );
}
type Action = {
  write: (path: string, body: unknown, method?: string) => Promise<unknown>;
  run: (action: () => Promise<unknown>, success: string) => Promise<void>;
  lang: Lang;
};
function StopForm({ target, write, run, lang }: Action & { target: string }) {
  const t = (a: string, b: string) => (lang === "en" ? a : b);
  return (
    <details>
      <summary>{t("Add stop", "സ്റ്റോപ്പ് ചേർക്കുക")}</summary>
      <form
        className="login"
        onSubmit={(e) => {
          const f = fields(e);
          run(
            () => write(target, f),
            t("Stop saved", "സ്റ്റോപ്പ് സേവ് ചെയ്തു"),
          );
        }}
      >
        <Field name="name" label="English" />
        <Field name="name_ml" label="മലയാളം" />
        <Field name="locality" label={t("Locality", "പ്രദേശം")} />
        <Field name="latitude" label={t("Latitude", "അക്ഷാംശം")} />
        <Field name="longitude" label={t("Longitude", "രേഖാംശം")} />
        <button className="action">{t("Save stop", "സേവ് ചെയ്യുക")}</button>
      </form>
    </details>
  );
}
const stopColumns = "reference,name,name_ml,locality,latitude,longitude";
type StopPreview = {
  valid: number;
  unchanged: number;
  errors: { row: number; message: string }[];
};

function StopImport({
  lang,
  token,
  busy,
  run,
}: Props & {
  busy: boolean;
  run: ReturnType<typeof useManage>["run"];
}) {
  const t = (en: string, ml: string) => (lang === "en" ? en : ml);
  const [csv, setCsv] = useState("");
  const [preview, setPreview] = useState<StopPreview>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  function edit(value: string) {
    setCsv(value);
    setPreview(undefined);
    setError("");
  }
  const post = (step: string) => ({
    path: "/school/stops/import/" + step,
    options: {
      method: "POST",
      headers: { Authorization: "Bearer " + token },
      body: JSON.stringify({ csv_text: csv }),
    },
  });
  return (
    <details>
      <summary>
        {t("Import stops from CSV", "CSV ഫയലിൽ നിന്ന് സ്റ്റോപ്പുകൾ ചേർക്കുക")}
      </summary>
      <div className="login">
        <p>
          {t(
            "Use a unique reference for each stop. Existing stops will not be overwritten.",
            "ഓരോ സ്റ്റോപ്പിനും വ്യത്യസ്ത കോഡ് നൽകുക. നിലവിലെ സ്റ്റോപ്പുകൾ മാറ്റില്ല.",
          )}
        </p>
        <a
          download="school-stops.csv"
          href={
            "data:text/csv;charset=utf-8," +
            encodeURIComponent(stopColumns + "\r\n")
          }
        >
          {t("Download CSV template", "CSV മാതൃക ഡൗൺലോഡ് ചെയ്യുക")}
        </a>
        <label className="field">
          {t("Choose stops file", "സ്റ്റോപ്പുകളുടെ ഫയൽ തിരഞ്ഞെടുക്കുക")}
          <input
            type="file"
            accept=".csv,text/csv"
            disabled={loading || busy}
            onChange={async (e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (!file) return;
              edit("");
              setLoading(true);
              try {
                if (file.size > 2000000)
                  throw new Error(t("File too large", "ഫയൽ വളരെ വലുതാണ്"));
                edit(await file.text());
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setLoading(false);
              }
            }}
          />
        </label>
        <label className="field">
          {t("Stop CSV", "സ്റ്റോപ്പുകളുടെ CSV")}
          <textarea
            rows={6}
            value={csv}
            placeholder={stopColumns}
            disabled={loading || busy}
            onChange={(e) => edit(e.target.value)}
          />
        </label>
        <button
          className="secondary"
          disabled={!csv.trim() || busy || loading}
          onClick={async () => {
            setLoading(true);
            setPreview(undefined);
            setError("");
            try {
              const { path, options } = post("preview");
              setPreview(await api<StopPreview>(path, options));
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setLoading(false);
            }
          }}
        >
          {t("Preview stops", "സ്റ്റോപ്പുകൾ പരിശോധിക്കുക")}
        </button>
        {error && <p role="alert">{error}</p>}
        {preview && (
          <div role="status">
            {preview.valid} {t("new", "പുതിയത്")} · {preview.unchanged}{" "}
            {t("unchanged", "മാറ്റമില്ലാത്തവ")}
            {preview.errors.map((e) => (
              <div key={e.row}>
                {t("Row", "വരി")} {e.row} · {e.message}
              </div>
            ))}
          </div>
        )}
        <button
          className="action"
          disabled={
            loading || busy || !preview?.valid || !!preview.errors.length
          }
          onClick={() => {
            const { path, options } = post("commit");
            run(
              async () => {
                await api(path, options);
                edit("");
              },
              t("Stops imported", "സ്റ്റോപ്പുകൾ ചേർത്തു"),
            );
          }}
        >
          {t("Import stops", "സ്റ്റോപ്പുകൾ ചേർക്കുക")}
        </button>
      </div>
    </details>
  );
}

export function Network({
  token,
  lang,
  school,
  onChange,
}: Props & { school: boolean; onChange: () => void }) {
  const { version, notice, busy, headers, run, write, setNotice } =
      useManage(token),
    t = (a: string, b: string) => (lang === "en" ? a : b);
  const [stops, setStops] = useState<Item[]>([]),
    [routes, setRoutes] = useState<Item[]>([]),
    [order, setOrder] = useState<string[]>([]),
    [choice, choose] = useState("");
  const [vehicles, setVehicles] = useState<Item[]>([]),
    [drivers, setDrivers] = useState<Item[]>([]),
    [services, setServices] = useState<Item[]>([]);
  useEffect(() => {
    Promise.all(
      ["stops", "routes", "vehicles", "drivers", "services"].map((s) =>
        api<Item[]>("/admin/" + s, { headers }),
      ),
    )
      .then(([a, b, c, d, e]) => {
        setStops(a);
        setRoutes(b);
        setVehicles(c);
        setDrivers(d);
        setServices(e);
      })
      .catch((e) => setNotice(e.message));
  }, [token, version]);
  const [routeSource, setRouteSource] = useState(""),
    [parent, setParent] = useState(""),
    [geometry, setGeometry] = useState(""),
    [draftName, setDraftName] = useState(""),
    [direction, setDirection] = useState("outbound");
  useEffect(() => {
    let active = true;
    if (routeSource === parent) return;
    if (!routeSource) {
      setParent("");
      setGeometry("");
      setDraftName("");
      setDirection("outbound");
      setOrder([]);
      return;
    }
    api<{
      name: string;
      direction: string;
      shape: { coordinates: number[][] };
      stops: { stop_id: string }[];
    }>("/admin/routes/" + routeSource, {
      headers: { Authorization: "Bearer " + token },
    })
      .then((route) => {
        if (active) {
          setGeometry(JSON.stringify(route.shape.coordinates));
          setOrder(route.stops.map((s) => s.stop_id));
          setDraftName(route.name);
          setDirection(route.direction);
          setParent(routeSource);
        }
      })
      .catch((err) => {
        if (active) {
          setNotice(err.message);
          setRouteSource("");
        }
      });
    return () => {
      active = false;
    };
  }, [routeSource, token, parent]);
  const resources: Record<string, Item[]> = {
    vehicles,
    drivers,
    services,
    routes,
    ...(school ? { stops } : {}),
  };
  const [resource, setResource] = useState("vehicles");
  async function download(path: string, file: string) {
    const r = await fetch("/api/v1" + path, { headers });
    if (!r.ok) throw Error("Download unavailable");
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = file;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return (
    <section className="panel">
      <h2>{t("Routes and operations", "റൂട്ടുകളും പ്രവർത്തനങ്ങളും")}</h2>
      <details>
        <summary>{t("Register driver", "ഡ്രൈവർ ചേർക്കുക")}</summary>
        <form
          className="login"
          onSubmit={(e) => {
            const f = fields(e);
            run(
              async () => {
                await write("/admin/drivers", f);
                onChange();
              },
              t("Driver registered", "ഡ്രൈവർ ചേർത്തു"),
            );
          }}
        >
          <Field name="login" label={t("Driver login", "ഡ്രൈവർ ലോഗിൻ")} />
          <Field
            type="password"
            name="password"
            label={t(
              "Initial password (10+ characters)",
              "പാസ്‌വേഡ് (10+ അക്ഷരം)",
            )}
          />
          <button className="action" disabled={busy}>
            {t("Register", "ചേർക്കുക")}
          </button>
        </form>
      </details>
      <details>
        <summary>{t("Archive fleet resource", "രേഖ ആർക്കൈവ് ചെയ്യുക")}</summary>
        <form
          className="login"
          onSubmit={(e) => {
            const f = fields(e);
            if (
              window.confirm(
                t("Archive this resource?", "ഈ രേഖ ആർക്കൈവ് ചെയ്യണോ?"),
              )
            )
              run(
                async () => {
                  await api("/admin/" + resource + "/" + f.id, {
                    method: "DELETE",
                    headers,
                  });
                  onChange();
                },
                t("Archived", "ആർക്കൈവ് ചെയ്തു"),
              );
          }}
        >
          <label className="field">
            {t("Resource type", "രേഖയുടെ തരം")}
            <select
              value={resource}
              onChange={(e) => setResource(e.target.value)}
            >
              {Object.keys(resources).map((r) => (
                <option key={r} value={r}>
                  {lang === "en"
                    ? r
                    : (
                        {
                          vehicles: "വാഹനങ്ങൾ",
                          drivers: "ഡ്രൈവർമാർ",
                          services: "സർവീസുകൾ",
                          routes: "റൂട്ടുകൾ",
                          stops: "സ്റ്റോപ്പുകൾ",
                        } as Record<string, string>
                      )[r]}
                </option>
              ))}
            </select>
          </label>
          <Select
            key={resource}
            name="id"
            label={t("Resource", "രേഖ")}
            items={resources[resource]}
          />
          <button className="secondary" disabled={busy}>
            {t("Archive", "ആർക്കൈവ് ചെയ്യുക")}
          </button>
        </form>
      </details>
      {school && <StopImport token={token} lang={lang} busy={busy} run={run} />}
      {school && (
        <StopForm target="/admin/stops" write={write} run={run} lang={lang} />
      )}
      <details>
        <summary>{t("Create directional route", "റൂട്ട് സൃഷ്ടിക്കുക")}</summary>
        <form
          className="login"
          onSubmit={(e) => {
            const f = fields(e);
            run(
              async () => {
                const coordinates = readLine(JSON.parse(f.coordinates));
                if (!coordinates)
                  throw Error(
                    t(
                      "Invalid route coordinates",
                      "റൂട്ട് പോയിന്റുകൾ അസാധുവാണ്",
                    ),
                  );
                await write("/admin/routes", {
                  name: f.name,
                  direction: f.direction,
                  parent_id: parent || null,
                  stop_ids: order,
                  coordinates,
                });
                setOrder([]);
                onChange();
              },
              t("Draft route saved", "റൂട്ട് സേവ് ചെയ്തു"),
            );
          }}
        >
          <label className="field">
            {t("Source route", "അടിസ്ഥാന റൂട്ട്")}
            <select
              value={routeSource}
              onChange={(e) => setRouteSource(e.target.value)}
            >
              <option value="">{t("New route", "പുതിയ റൂട്ട്")}</option>
              {routes
                .filter((r) => r.state === "published")
                .map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} · v{r.version}
                  </option>
                ))}
            </select>
          </label>
          <label className="field">
            {t("Route name", "റൂട്ടിന്റെ പേര്")}
            <input
              name="name"
              required
              value={draftName}
              onChange={(e) => setDraftName(e.target.value)}
            />
          </label>
          <label className="field">
            {t("Direction", "ദിശ")}
            <select
              name="direction"
              value={direction}
              onChange={(e) => setDirection(e.target.value)}
            >
              <option value="outbound">
                {school
                  ? t("Outbound · Drop-off", "സ്കൂളിൽ നിന്ന് · ഇറക്കാൻ")
                  : "outbound"}
              </option>
              <option value="inbound">
                {school
                  ? t("Inbound · Pickup", "സ്കൂളിലേക്ക് · കയറ്റാൻ")
                  : "inbound"}
              </option>
            </select>
          </label>
          <label className="field">
            {t(
              "Add stops in travel order",
              "യാത്രാക്രമത്തിൽ സ്റ്റോപ്പുകൾ ചേർക്കുക",
            )}
            <select value={choice} onChange={(e) => choose(e.target.value)}>
              <option value="">—</option>
              {stops.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="secondary"
            onClick={() => {
              if (choice) setOrder([...order, choice]);
            }}
          >
            {t("Add occurrence", "സ്റ്റോപ്പ് ചേർക്കുക")}
          </button>
          <ol>
            {order.map((id, i) => (
              <li key={i}>
                {stops.find((s) => s.id === id)?.name}{" "}
                <button
                  type="button"
                  onClick={() => setOrder(order.filter((_, j) => j !== i))}
                >
                  ×
                </button>
              </li>
            ))}
          </ol>
          <RouteGeometry
            value={geometry}
            change={setGeometry}
            lang={lang}
            stops={order.flatMap((id) => stops.find((s) => s.id === id) ?? [])}
          />
          <button
            disabled={busy || order.length < 2 || routeSource !== parent}
            className="action"
          >
            {t("Save draft", "ഡ്രാഫ്റ്റ് സേവ് ചെയ്യുക")}
          </button>
        </form>
        {routes
          .filter((r) => r.state === "draft")
          .map((r) => (
            <div key={r.id} className="table-row">
              {r.name} · v{r.version}
              <button
                className="secondary"
                onClick={() =>
                  run(
                    async () => {
                      await write("/admin/routes/" + r.id + "/publish", {});
                      onChange();
                    },
                    t("Published", "പ്രസിദ്ധീകരിച്ചു"),
                  )
                }
              >
                {t("Publish", "പ്രസിദ്ധീകരിക്കുക")}
              </button>
            </div>
          ))}
      </details>
      <details>
        <summary>
          {t("Change assigned vehicle or driver", "വാഹനമോ ഡ്രൈവറോ മാറ്റുക")}
        </summary>
        <form
          className="login"
          onSubmit={(e) => {
            const { service, ...f } = fields(e);
            run(
              async () => {
                await write("/admin/services/" + service, f, "PATCH");
                onChange();
              },
              t("Assignment updated", "അസൈൻമെന്റ് പുതുക്കി"),
            );
          }}
        >
          <Select
            label={t("Departure", "സർവീസ്")}
            name="service"
            items={services}
          />
          <Select
            label={t("Vehicle", "വാഹനം")}
            name="vehicle_id"
            items={vehicles}
          />
          <Select
            label={t("Driver", "ഡ്രൈവർ")}
            name="driver_id"
            items={drivers}
          />
          <button className="action" disabled={busy}>
            {t("Save", "സേവ് ചെയ്യുക")}
          </button>
        </form>
      </details>
      <details>
        <summary>{t("Cancel a departure", "സർവീസ് റദ്ദാക്കുക")}</summary>
        <form
          className="login"
          onSubmit={(e) => {
            const { service, ...f } = fields(e);
            run(
              () => write("/admin/services/" + service + "/exceptions", f),
              t("Departure cancelled", "സർവീസ് റദ്ദാക്കി"),
            );
          }}
        >
          <Select
            name="service"
            label={t("Departure", "സർവീസ്")}
            items={services}
          />
          <Field
            name="service_date"
            label={t("Service date", "തീയതി")}
            type="date"
          />
          <button disabled={busy} className="action">
            {t("Cancel departure", "സർവീസ് റദ്ദാക്കുക")}
          </button>
        </form>
      </details>
      {!school && (
        <details>
          <summary>{t("Vehicle QR stickers", "വാഹന QR സ്റ്റിക്കറുകൾ")}</summary>
          {vehicles
            .filter((v) => v.public_ref)
            .map((v) => (
              <div className="table-row" key={v.id}>
                {v.label}
                <button
                  className="secondary"
                  onClick={() =>
                    run(
                      () =>
                        download(
                          "/operator/vehicles/" + v.id + "/qr",
                          v.public_ref + ".svg",
                        ),
                      t("QR downloaded", "QR ഡൗൺലോഡ് ചെയ്തു"),
                    )
                  }
                >
                  {t("Download QR", "QR ഡൗൺലോഡ്")}
                </button>
              </div>
            ))}
        </details>
      )}
      <button
        className="secondary"
        style={{ marginTop: 12 }}
        onClick={() =>
          run(
            () => download("/admin/billing/usage.csv", "usage.csv"),
            t("Exported", "എക്‌സ്‌പോർട്ട് ചെയ്തു"),
          )
        }
      >
        {t("Export usage CSV", "ഉപയോഗം CSV")}
      </button>
      <p role="status">{notice}</p>
    </section>
  );
}
type SchoolAssignment = {
  id: string;
  student_name: string;
  student_ref: string;
  contact: string;
  route: string;
  label: string;
  departure: string;
  stop: string;
  stop_ml: string;
  sequence: number;
  valid_from: string | null;
  valid_until: string | null;
};

export function School({ token, lang }: Props) {
  const t = (a: string, b: string) => (lang === "en" ? a : b),
    { version, headers, run, write, notice, busy, setNotice } =
      useManage(token);
  const [delivery, setDelivery] = useState<Item>(),
    [pair, setPair] = useState("");
  useEffect(() => {
    setPair("");
    api<Item>("/school/delivery", { headers })
      .then(setDelivery)
      .catch((e) => setNotice(e.message));
  }, [token, version]);
  const [assignments, setAssignments] = useState<SchoolAssignment[]>([]);
  const [students, setStudents] = useState<Item[]>([]),
    [guardians, setGuardians] = useState<Item[]>([]),
    [services, setServices] = useState<Item[]>([]),
    [stops, setStops] = useState<Item[]>([]);
  const [csv, setCsv] = useState(""),
    [preview, setPreview] = useState(false),
    [service, setService] = useState("");
  useEffect(() => {
    let active = true;
    Promise.all([
      api<Item[]>("/school/students", { headers }),
      api<Item[]>("/school/guardians", { headers }),
      api<Item[]>("/admin/services", { headers }),
      api<SchoolAssignment[]>("/school/assignments", { headers }),
    ])
      .then(([s, g, v, existing]) => {
        if (!active) return;
        setAssignments(existing);
        setStudents(s);
        setGuardians(g);
        setServices(v);
      })
      .catch((e) => {
        if (active) setNotice(e.message);
      });
    return () => {
      active = false;
    };
  }, [token, version]);
  useEffect(() => {
    let active = true;
    setStops([]);
    const r = services.find((s) => s.id === service);
    if (r)
      api<{ stops: Item[] }>("/admin/routes/" + r.route_id, { headers })
        .then((d) => {
          if (active) setStops(d.stops);
        })
        .catch((e) => setNotice(e.message));
    return () => {
      active = false;
    };
  }, [service, services]);
  return (
    <section className="panel">
      <h2>{t("School transport", "സ്കൂൾ ഗതാഗതം")}</h2>
      {delivery && (
        <details>
          <summary>
            {t("Guardian alerts", "രക്ഷിതാക്കൾക്കുള്ള അറിയിപ്പുകൾ")} ·{" "}
            {delivery.notification_channel}
          </summary>
          <p>
            {t("School ID", "സ്കൂൾ ഐഡി")} · {delivery.id}
          </p>
          <p>
            {t(
              "Switching cancels pending alerts and invalidates tracking links and paired devices.",
              "മാറ്റിയാൽ ലിങ്കുകളും അയക്കാനുള്ള അറിയിപ്പുകളും റദ്ദാകും. ഉപകരണങ്ങൾ വീണ്ടും ബന്ധിപ്പിക്കണം.",
            )}
          </p>
          {delivery.provisioned ? (
            <button
              disabled={busy}
              onClick={() =>
                run(
                  () =>
                    write(
                      "/school/delivery",
                      {
                        notification_channel:
                          delivery.notification_channel === "app"
                            ? "whatsapp"
                            : "app",
                      },
                      "PUT",
                    ),
                  t("Delivery updated", "പുതുക്കി"),
                )
              }
            >
              {delivery.notification_channel === "app"
                ? t("Switch to dedicated WhatsApp", "വാട്ട്സ്ആപ്പിലേക്കു മാറുക")
                : t("Switch to branded app", "സ്കൂൾ ആപ്പിലേക്കു മാറുക")}
            </button>
          ) : (
            <p>
              {t(
                "Contact the platform team for a dedicated WhatsApp number.",
                "വാട്ട്സ്ആപ്പ് നമ്പറിനായി പ്ലാറ്റ്ഫോം ടീമിനെ ബന്ധപ്പെടുക.",
              )}
            </p>
          )}
        </details>
      )}
      <details>
        <summary>{t("Import students", "വിദ്യാർത്ഥികളെ ചേർക്കുക")}</summary>
        <div className="login">
          <label className="field">
            {t(
              "CSV with reference,display_name columns",
              "reference,display_name ഉള്ള CSV",
            )}
            <textarea
              rows={5}
              value={csv}
              onChange={(e) => {
                setCsv(e.target.value);
                setPreview(false);
              }}
            />
          </label>
          <button
            className="secondary"
            onClick={async () => {
              try {
                const r = await api<{
                  valid: number;
                  errors: { row: number }[];
                }>("/school/students/import/preview", {
                  headers,
                  method: "POST",
                  body: JSON.stringify({ csv_text: csv }),
                });
                setPreview(!r.errors.length && r.valid > 0);
                setNotice(
                  r.errors.length
                    ? "Invalid rows · " + r.errors.map((e) => e.row).join(", ")
                    : r.valid +
                        " " +
                        t("students ready", "വിദ്യാർത്ഥികൾ തയ്യാറാണ്"),
                );
              } catch (e) {
                setNotice((e as Error).message);
              }
            }}
          >
            {t("Preview", "പരിശോധിക്കുക")}
          </button>
          <button
            disabled={!preview || busy}
            className="action"
            onClick={() =>
              run(
                async () => {
                  await write("/school/students/import/commit", {
                    csv_text: csv,
                  });
                  setPreview(false);
                  setCsv("");
                },
                t("Import complete", "ഇറക്കുമതി പൂർത്തിയായി"),
              )
            }
          >
            {t("Import", "ചേർക്കുക")}
          </button>
        </div>
      </details>
      <details>
        <summary>
          {t("Guardian verification", "രക്ഷിതാവിന്റെ സ്ഥിരീകരണം")}
        </summary>
        <form
          className="login"
          onSubmit={(e) => {
            const f = fields(e);
            run(
              () =>
                write("/school/guardians", {
                  contact: f.contact,
                  consent: f.consent === "on",
                }),
              t("Guardian saved", "രക്ഷിതാവിനെ ചേർത്തു"),
            );
          }}
        >
          <Field
            name="contact"
            label={t("WhatsApp sender ID", "WhatsApp ഐഡി")}
          />
          <label>
            <input type="checkbox" name="consent" />{" "}
            {t(
              "School has recorded guardian consent",
              "രക്ഷിതാവിന്റെ സമ്മതം രേഖപ്പെടുത്തി",
            )}
          </label>
          <button disabled={busy} className="action">
            {t("Save", "സേവ് ചെയ്യുക")}
          </button>
        </form>
        {pair && (
          <p role="status" style={{ overflowWrap: "anywhere" }}>
            {t(
              "Give privately to this guardian within 15 minutes",
              "15 മിനിറ്റിനകം രക്ഷിതാവിന് സ്വകാര്യമായി നൽകുക",
            )}{" "}
            · {pair}{" "}
            <button onClick={() => setPair("")}>
              {t("Hide", "മറയ്ക്കുക")}
            </button>
          </p>
        )}
        {guardians.map((g) => (
          <div className="table-row" key={g.id}>
            <b>{g.contact}</b>
            {delivery?.notification_channel === "app" &&
              g.verified &&
              g.consent && (
                <button
                  disabled={busy}
                  onClick={() => {
                    setPair("");
                    api<{ code: string }>(
                      "/school/guardians/" + g.id + "/pair",
                      { headers, method: "POST" },
                    )
                      .then((r) => setPair(g.contact + " · " + r.code))
                      .catch((e) => setNotice(e.message));
                  }}
                >
                  {t("Pair device", "ഉപകരണം ബന്ധിപ്പിക്കുക")}
                </button>
              )}
            <button
              className="secondary"
              disabled={busy}
              onClick={() =>
                run(
                  () =>
                    write(
                      "/school/guardians/" +
                        g.id +
                        (g.verified ? "/revoke" : "/verify"),
                      {},
                    ),
                  t("Access updated", "അനുമതി പുതുക്കി"),
                )
              }
            >
              {g.verified
                ? t("Revoke access", "അനുമതി പിൻവലിക്കുക")
                : t("Verify guardian", "സ്ഥിരീകരിക്കുക")}
            </button>
          </div>
        ))}
      </details>
      <details>
        <summary>
          {t("Assign student transport", "വിദ്യാർത്ഥിയുടെ സർവീസ്")}
        </summary>
        <form
          className="login"
          onSubmit={(e) => {
            const f = fields(e);
            run(
              () =>
                write("/school/assignments", {
                  ...f,
                  service_id: service,
                  valid_from: f.valid_from || null,
                  valid_until: f.valid_until || null,
                }),
              t("Assignment saved", "അസൈൻമെന്റ് സേവ് ചെയ്തു"),
            );
          }}
        >
          <Select
            name="reference"
            label={t("Student", "വിദ്യാർത്ഥി")}
            items={students.map((s) => ({ ...s, id: s.reference! }))}
          />
          <Select
            name="guardian_id"
            label={t("Guardian", "രക്ഷിതാവ്")}
            items={guardians}
          />
          <label className="field">
            {t("Service", "സർവീസ്")}
            <select
              value={service}
              onChange={(e) => setService(e.target.value)}
              required
            >
              <option value="">—</option>
              {services.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.route}
                </option>
              ))}
            </select>
          </label>
          <Select
            name="occurrence_id"
            label={t("Assigned stop", "സ്റ്റോപ്പ്")}
            items={stops}
          />
          <Field
            name="valid_from"
            type="date"
            required={false}
            label={t("Valid from (optional)", "ആരംഭ തീയതി (ഐച്ഛികം)")}
          />
          <Field
            name="valid_until"
            type="date"
            required={false}
            label={t("Valid through (optional)", "അവസാന തീയതി (ഐച്ഛികം)")}
          />
          <button disabled={busy} className="action">
            {t("Save assignment", "സേവ് ചെയ്യുക")}
          </button>
        </form>
      </details>
      <details>
        <summary>
          {t("Current assignments", "യാത്രാ ക്രമീകരണങ്ങൾ")} (
          {assignments.length})
        </summary>
        {!assignments.length && (
          <p>{t("No assignments yet.", "ഇതുവരെ ആരെയും ചേർത്തിട്ടില്ല.")}</p>
        )}
        {assignments.map((a) => {
          const stop = lang === "ml" ? a.stop_ml || a.stop : a.stop;
          const service = [a.label, a.route, a.departure.slice(0, 5)].join(
            " · ",
          );
          return (
            <div className="table-row" key={a.id}>
              <div>
                <b>
                  {a.student_name} ({a.student_ref})
                </b>{" "}
                · {a.contact}
                <div>{service}</div>
                <div>
                  #{a.sequence} · {stop}
                </div>
                {(a.valid_from || a.valid_until) && (
                  <small>
                    {a.valid_from ?? "…"} – {a.valid_until ?? "…"}
                  </small>
                )}
              </div>
              <button
                disabled={busy}
                className="secondary"
                aria-label={
                  t("Remove assignment for ", "യാത്ര ഒഴിവാക്കുക · ") +
                  a.student_name +
                  " · " +
                  stop
                }
                onClick={() => {
                  if (
                    !window.confirm(
                      [
                        t(
                          "Remove this assignment? Tracking access for this assignment will end.",
                          "ഈ യാത്ര ഒഴിവാക്കണോ? ഇതുമായി ബന്ധപ്പെട്ട ട്രാക്കിങ് അവസാനിക്കും.",
                        ),
                        a.student_name +
                          " (" +
                          a.student_ref +
                          ") · " +
                          a.contact,
                        service,
                        "#" + a.sequence + " · " + stop,
                      ].join("\n"),
                    )
                  )
                    return;
                  run(
                    () =>
                      write("/school/assignments/" + a.id, undefined, "DELETE"),
                    t("Assignment removed", "യാത്ര ഒഴിവാക്കി"),
                  );
                }}
              >
                {t("Remove", "ഒഴിവാക്കുക")}
              </button>
            </div>
          );
        })}
      </details>
      <details>
        <summary>{t("School holiday", "സ്കൂൾ അവധി")}</summary>
        <form
          className="login"
          onSubmit={(e) => {
            const f = fields(e);
            run(
              () => write("/school/calendar", f),
              t("Holiday saved", "അവധി ചേർത്തു"),
            );
          }}
        >
          <Field name="day" label={t("Date", "തീയതി")} type="date" />
          <Field name="reason" label={t("Reason", "കാരണം")} />
          <button className="action">
            {t("Add holiday", "അവധി ചേർക്കുക")}
          </button>
        </form>
      </details>
      <p role="status">{notice}</p>
    </section>
  );
}
