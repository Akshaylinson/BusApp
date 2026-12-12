"use client";
import { useEffect, useState } from "react";
import {
  api,
  Header,
  localTime,
  Service,
  State,
  Stop,
  useLanguage,
} from "@transit/web-ui/client";
import { Diagram } from "./diagram";

export default function Board() {
  const { lang, t, toggle } = useLanguage();
  const [stops, setStops] = useState<Stop[]>([]),
    [line, setLine] = useState<Stop[]>([]),
    [services, setServices] = useState<Service[]>([]);
  const [from, setFrom] = useState(""),
    [to, setTo] = useState(""),
    [tab, setTab] = useState("services"),
    [query, setQuery] = useState({ search: "" });
  const [busy, setBusy] = useState(true),
    [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    Promise.all([
      api<Stop[]>("/public/stops"),
      api<Service[]>("/public/buses/search" + query.search),
    ])
      .then(async ([s, items]) => {
        if (!alive) return;
        setStops(s);
        setServices(items);
        setLine([]);
        if (items[0]) {
          const itinerary = await api<{ stops: Stop[] }>(
            "/public/services/" + items[0].service_id,
          );
          if (alive) setLine(itinerary.stops);
        }
      })
      .catch((e) => {
        if (alive) setError(e.message);
      })
      .finally(() => {
        if (alive) setBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [query]);
  function search(e: React.FormEvent) {
    e.preventDefault();
    if (from && from === to) {
      setError(
        t(
          "Choose two different stops.",
          "വ്യത്യസ്ത സ്റ്റോപ്പുകൾ തിരഞ്ഞെടുക്കുക.",
        ),
      );
      return;
    }
    const p = new URLSearchParams();
    if (from) p.set("pickup_id", from);
    if (to) p.set("destination_id", to);
    const q = p.size ? "?" + p : "";
    setError("");
    setTab("services");
    setBusy(true);
    setQuery({ search: q });
  }
  const select = (label: string, value: string, set: (v: string) => void) => (
    <label className="field">
      {label}
      <select value={value} onChange={(e) => set(e.target.value)}>
        <option value="">{t("Any stop", "എല്ലാ സ്റ്റോപ്പുകളും")}</option>
        {stops.map((s) => (
          <option key={s.id} value={s.id}>
            {lang === "ml" ? s.name_ml : s.name} · {s.locality}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <>
      <Header lang={lang} toggle={toggle} />
      <main className="wrap">
        <section className="hero">
          <div>
            <div className="kicker">
              {t(
                "Kerala / Private bus services",
                "കേരളം / സ്വകാര്യ ബസ് സർവീസുകൾ",
              )}
            </div>
            <h1>{t("Departure board", "പുറപ്പെടൽ ബോർഡ്")}</h1>
            <p>
              {t(
                "Find a direct bus between stops and follow your service once its trip begins.",
                "സ്റ്റോപ്പുകൾക്കിടയിലെ നേരിട്ടുള്ള ബസ് കണ്ടെത്തി യാത്ര ആരംഭിക്കുമ്പോൾ പിന്തുടരുക.",
              )}
            </p>
          </div>
          <Diagram stops={line} ml={lang === "ml"} />
        </section>
        <form className="panel filters" onSubmit={search}>
          {select(t("Pickup stop", "കയറുന്ന സ്റ്റോപ്പ്"), from, setFrom)}
          <button
            className="swap"
            type="button"
            aria-label={t("Swap stops", "സ്റ്റോപ്പുകൾ മാറ്റുക")}
            onClick={() => {
              setFrom(to);
              setTo(from);
            }}
          >
            ⇄
          </button>
          {select(t("Destination", "ഇറങ്ങുന്ന സ്റ്റോപ്പ്"), to, setTo)}
          <button className="action">
            {t("Find buses", "ബസ് കണ്ടെത്തുക")} →
          </button>
        </form>
        <div className="section-title">
          <h2>
            {tab === "services"
              ? t("Service directory", "സർവീസ് പട്ടിക")
              : t("Stop directory", "സ്റ്റോപ്പ് പട്ടിക")}
          </h2>
          <div className="tabs">
            {["services", "stops"].map((v, i) => (
              <button
                key={v}
                aria-pressed={tab === v}
                onClick={() => setTab(v)}
              >
                {i ? t("Stops", "സ്റ്റോപ്പുകൾ") : t("Services", "സർവീസുകൾ")}
              </button>
            ))}
          </div>
        </div>
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        {busy ? (
          <p role="status">{t("Loading services…", "ലോഡ് ചെയ്യുന്നു…")}</p>
        ) : tab === "stops" ? (
          <ul className="panel directory">
            {stops.map((s) => (
              <li className="spread" key={s.id}>
                <b>{lang === "ml" ? s.name_ml : s.name}</b>
                <small>{s.locality}</small>
              </li>
            ))}
          </ul>
        ) : services.length ? (
          <div className="cards">
            {services.map((s) => (
              <article className="card" key={s.service_id}>
                <div className="spread">
                  <span className="bus">{s.label}</span>
                  <State value={s.status} lang={lang} />
                </div>
                <div>
                  <h3>{s.name}</h3>
                  <p>{s.operator}</p>
                </div>
                <div className="spread card-foot">
                  <span>{localTime(s.departure)} IST</span>
                  <a
                    className="textlink"
                    href={"/b/" + s.public_ref + "?service=" + s.service_id}
                  >
                    {t("View service", "സർവീസ് കാണുക")} ↗
                  </a>
                </div>
              </article>
            ))}
          </div>
        ) : (
          !error && (
            <p className="empty">
              {t(
                "No direct services match these stops.",
                "ഈ സ്റ്റോപ്പുകൾക്കിടയിൽ നേരിട്ടുള്ള സർവീസ് ലഭ്യമല്ല.",
              )}
            </p>
          )
        )}
      </main>
    </>
  );
}
