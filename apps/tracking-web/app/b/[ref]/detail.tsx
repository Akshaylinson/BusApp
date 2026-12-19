"use client";
import { useEffect, useState } from "react";
import {
  api,
  Header,
  State,
  Stop,
  Trip,
  useLanguage,
} from "@transit/web-ui/client";
import DemoReminder from "../../demo-reminder";
import LiveMap from "../../live-map";
import { Diagram } from "../../diagram";
type Bus = {
  public_ref: string;
  operator: string;
  label: string;
  trip_id: string | null;
};
export default function Detail({
  reference,
  service,
}: {
  reference: string;
  service?: string;
}) {
  const { lang, t, toggle } = useLanguage();
  const [links, setLinks] = useState<{
    whatsapp: string;
    android_store: string;
    ios_store: string;
    map_style: string;
    demo: boolean;
  } | null>(null);
  useEffect(() => {
    api<NonNullable<typeof links>>("/public/links")
      .then(setLinks)
      .catch(() => {});
  }, []);
  const [bus, setBus] = useState<Bus | null>(null),
    [trip, setTrip] = useState<Trip | null>(null),
    [error, setError] = useState("");
  const [scheduled, setScheduled] = useState<{
    name: string;
    stops: Stop[];
    public_ref: string;
  } | null>(null);
  useEffect(() => {
    let active = true,
      ws: WebSocket | undefined,
      timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const v = await api<Bus>(
          "/public/vehicles/" + encodeURIComponent(reference),
        );
        if (!active) return;
        setBus(v);
        setError("");
        setTrip(null);
        if (v.trip_id) {
          const snap = await api<Trip>(
            "/public/trips/" + v.trip_id + "/status",
          );
          if (!active) return;
          setTrip(snap);
          ws = new WebSocket(
            (location.protocol === "https:" ? "wss://" : "ws://") +
              location.host +
              "/ws/public/trips/" +
              v.trip_id,
          );
          ws.onmessage = (e) => {
            if (active) {
              setTrip(JSON.parse(e.data));
              setError("");
            }
          };
          ws.onclose = () => {
            if (active) {
              setTrip(null);
              setError("Reconnecting…");
              timer = setTimeout(load, 1500);
            }
          };
        } else {
          if (service) {
            const s = await api<{
              name: string;
              stops: Stop[];
              public_ref: string;
            }>("/public/services/" + encodeURIComponent(service));
            if (active && s.public_ref === reference) setScheduled(s);
          }
          if (active) timer = setTimeout(load, 15000);
        }
      } catch (e) {
        if (active) {
          setError((e as Error).message);
          setTrip(null);
          timer = setTimeout(load, 5000);
        }
      }
    }
    load();
    return () => {
      active = false;
      clearTimeout(timer);
      ws?.close();
    };
  }, [reference, service]);
  const stations = trip?.stops ?? scheduled?.stops ?? [];
  return (
    <>
      <Header lang={lang} toggle={toggle} />
      <main className="wrap">
        <a className="back" href="/">
          ← {t("Departure board", "പുറപ്പെടൽ ബോർഡ്")}
        </a>
        <section className="hero">
          <div>
            <div className="kicker">{bus?.operator ?? reference}</div>
            <h1>{bus?.label ?? t("Bus service", "ബസ് സർവീസ്")}</h1>
            <p>{trip?.route ?? scheduled?.name ?? reference}</p>
          </div>
          <Diagram
            stops={stations}
            latitude={trip?.latitude}
            longitude={trip?.longitude}
            ml={lang === "ml"}
          />
        </section>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {bus ? (
          <section className="panel">
            <div className="spread">
              <h2>{t("Trip status", "യാത്രയുടെ സ്ഥിതി")}</h2>
              <State
                value={trip?.status ?? (bus.trip_id ? "UNKNOWN" : "IDLE")}
                lang={lang}
              />
            </div>
            <p className="muted">
              {trip?.last_updated_at
                ? t("Last GPS update", "അവസാന GPS അപ്ഡേറ്റ്") +
                  " · " +
                  new Date(trip.last_updated_at).toLocaleTimeString(
                    lang === "en" ? "en-IN" : "ml-IN",
                    { timeZone: "Asia/Kolkata" },
                  ) +
                  " IST"
                : bus.trip_id
                  ? t(
                      "Waiting for a GPS update.",
                      "GPS അപ്ഡേറ്റിനായി കാത്തിരിക്കുന്നു.",
                    )
                  : t(
                      "No active trip. Live tracking starts when the driver begins the service.",
                      "സജീവ യാത്രയില്ല. ഡ്രൈവർ സർവീസ് ആരംഭിക്കുമ്പോൾ ട്രാക്കിംഗ് ലഭ്യമാകും.",
                    )}
            </p>
            {bus.trip_id && links?.demo && (
              <DemoReminder reference={reference} lang={lang} />
            )}
            {trip?.stale && (
              <p role="status">
                {t("Delayed GPS · Showing the last reported position.", "GPS വൈകുന്നു · അവസാനം ലഭിച്ച സ്ഥാനമാണ് കാണിക്കുന്നത്.")}
              </p>
            )}
            {trip && links?.map_style && (
              <LiveMap
                style={links.map_style}
                coordinates={trip.coordinates}
                latitude={trip.latitude}
                longitude={trip.longitude}
              />
            )}
            {links && (
              <div className="row">
                {bus.trip_id && links.whatsapp && (
                  <a
                    className="action"
                    href={
                      "https://wa.me/" +
                      links.whatsapp.replace(/\D/g, "") +
                      "?text=" +
                      encodeURIComponent("BOARD " + reference)
                    }
                  >
                    {t("Set WhatsApp reminder", "WhatsApp ഓർമ്മപ്പെടുത്തൽ")}
                  </a>
                )}
                {links.android_store && (
                  <a className="secondary" href={links.android_store}>
                    Google Play
                  </a>
                )}
                {links.ios_store && (
                  <a className="secondary" href={links.ios_store}>
                    App Store
                  </a>
                )}
                <a
                  className="textlink"
                  href={"/b/" + encodeURIComponent(reference)}
                >
                  {t("Open bus link", "ബസ് ലിങ്ക് തുറക്കുക")}
                </a>
              </div>
            )}
            {stations.length > 0 && (
              <ol className="stations">
                {stations.map((s) => (
                  <li key={s.id} className={s.passed ? "passed" : ""}>
                    {lang === "ml" ? s.name_ml : s.name}
                    <small>
                      {s.passed
                        ? t("Passed", "പിന്നിട്ടു")
                        : s.eta_seconds != null
                          ? "~" +
                            Math.ceil(s.eta_seconds / 60) +
                            " " +
                            t("min", "മിനിറ്റ്")
                          : ""}
                    </small>
                  </li>
                ))}
              </ol>
            )}
          </section>
        ) : (
          !error && <p>{t("Loading bus…", "ലോഡ് ചെയ്യുന്നു…")}</p>
        )}
      </main>
    </>
  );
}
