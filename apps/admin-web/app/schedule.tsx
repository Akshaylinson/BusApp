"use client";
import { useEffect, useState } from "react";
import { api, Lang, localTime } from "@transit/web-ui/client";
type Choice = {
  id: string;
  name?: string;
  state?: string;
  version?: number;
  login?: string;
  label?: string;
};
type Departure = {
  id: string;
  route: string;
  driver: string;
  label: string;
  departure: string;
};
export default function Schedule({
  token,
  lang,
  onChange,
}: {
  token: string;
  lang: Lang;
  onChange: () => void;
}) {
  const t = (en: string, ml: string) => (lang === "ml" ? ml : en);
  const [vehicles, setVehicles] = useState<Choice[]>([]),
    [drivers, setDrivers] = useState<Choice[]>([]),
    [routes, setRoutes] = useState<Choice[]>([]),
    [services, setServices] = useState<Departure[]>([]);
  const [label, setLabel] = useState(""),
    [error, setError] = useState(""),
    [saved, setSaved] = useState(""),
    [busy, setBusy] = useState(false),
    [version, update] = useState(0);
  useEffect(() => {
    let active = true;
    const headers = { Authorization: "Bearer " + token };
    Promise.all([
      api<Choice[]>("/admin/vehicles", { headers }),
      api<Choice[]>("/admin/drivers", { headers }),
      api<Choice[]>("/admin/routes", { headers }),
      api<Departure[]>("/admin/services", { headers }),
    ])
      .then(([v, d, r, s]) => {
        if (active) {
          setVehicles(v);
          setDrivers(d);
          setRoutes(r.filter((route) => route.state === "published"));
          setServices(s);
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [token, version]);
  async function submit(path: string, body: object, message: string) {
    setBusy(true);
    setError("");
    setSaved("");
    try {
      await api("/admin/" + path, {
        method: "POST",
        headers: { Authorization: "Bearer " + token },
        body: JSON.stringify(body),
      });
      setSaved(message);
      setLabel("");
      update((v) => v + 1);
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel">
      <h2>{t("Fleet setup", "ഫ്ലീറ്റ് ക്രമീകരണം")}</h2>
      <details>
        <summary>{t("Register a vehicle", "വാഹനം രജിസ്റ്റർ ചെയ്യുക")}</summary>
        <form
          className="login"
          onSubmit={(e) => {
            e.preventDefault();
            submit(
              "vehicles",
              { label },
              t("Vehicle registered.", "വാഹനം രജിസ്റ്റർ ചെയ്തു."),
            );
          }}
        >
          <label className="field">
            {t("Vehicle label", "വാഹനത്തിന്റെ പേര്")}
            <input
              required
              maxLength={60}
              value={label}
              onChange={(e) => setLabel(e.target.value)}
            />
          </label>
          <button disabled={busy} className="action">
            {t("Register vehicle", "രജിസ്റ്റർ ചെയ്യുക")}
          </button>
        </form>
      </details>
      <details>
        <summary>
          {t("Schedule a daily departure", "പ്രതിദിന സർവീസ് ചേർക്കുക")}
        </summary>
        <form
          className="login"
          onSubmit={(e) => {
            e.preventDefault();
            const form = new FormData(e.currentTarget);
            const values = Object.fromEntries(form);
            const weekdays = form
              .getAll("weekday")
              .reduce<number>((mask, day) => mask | (1 << Number(day)), 0);
            submit(
              "services",
              {
                ...values,
                weekdays,
                valid_from: values.valid_from || null,
                valid_until: values.valid_until || null,
              },
              t("Daily departure saved.", "സർവീസ് ചേർത്തു."),
            );
          }}
        >
          {(
            [
              ["route_id", t("Route", "റൂട്ട്"), routes],
              ["driver_id", t("Driver", "ഡ്രൈവർ"), drivers],
              ["vehicle_id", t("Vehicle", "വാഹനം"), vehicles],
            ] as [string, string, Choice[]][]
          ).map(([name, title, choices]) => (
            <label key={name} className="field">
              {title}
              <select required name={name}>
                {choices.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name ?? c.login ?? c.label}
                    {c.version ? " · v" + c.version : ""}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <label className="field">
            {t("Departure (IST)", "പുറപ്പെടുന്ന സമയം (IST)")}
            <input required type="time" name="departure" />
          </label>
          <fieldset>
            <legend>{t("Travel days", "യാത്രാ ദിവസങ്ങൾ")}</legend>
            {(lang === "ml"
              ? ["തി", "ചൊ", "ബു", "വ്യാ", "വെ", "ശ", "ഞാ"]
              : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
            ).map((day, i) => (
              <label key={day}>
                <input
                  type="checkbox"
                  name="weekday"
                  value={i}
                  defaultChecked
                />
                {day}{" "}
              </label>
            ))}
          </fieldset>
          <label className="field">
            {t("Valid from (optional)", "ആരംഭ തീയതി (ഐച്ഛികം)")}
            <input name="valid_from" type="date" />
          </label>
          <label className="field">
            {t("Valid through (optional)", "അവസാന തീയതി (ഐച്ഛികം)")}
            <input name="valid_until" type="date" />
          </label>
          <button className="action" disabled={busy}>
            {t("Save departure", "സേവ് ചെയ്യുക")}
          </button>
        </form>
      </details>
      {services.map((s) => (
        <div className="table-row" key={s.id}>
          <span>
            {s.route}
            <small style={{ display: "block" }}>
              {s.label} · {s.driver}
            </small>
          </span>
          <b>{localTime(s.departure)} IST</b>
        </div>
      ))}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {saved && <p role="status">{saved}</p>}
    </section>
  );
}
