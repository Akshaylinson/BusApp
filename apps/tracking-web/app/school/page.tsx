"use client";
import { useEffect, useState } from "react";
import { api, Header, State, useLanguage } from "@transit/web-ui/client";
type Position = {
  label: string;
  stop: string;
  stop_ml: string;
  status: string;
  eta_seconds: number | null;
  last_updated_at: string | null;
  latitude: number | null;
  longitude: number | null;
};
export default function School() {
  const { lang, t, toggle } = useLanguage(),
    [position, setPosition] = useState<Position | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    let current = true,
      ws: WebSocket | undefined,
      refresh: ReturnType<typeof setInterval>,
      retry: ReturnType<typeof setTimeout>;
    const token = location.hash.slice(1);
    if (token) history.replaceState(null, "", location.pathname);
    async function open(id: string) {
      const snapshot = await api<Position>(
        "/school/tracking/trips/" + id + "/status",
      );
      if (!current) return;
      setPosition(snapshot);
      setError("");
      clearInterval(refresh);
      refresh = setInterval(() => {
        api<Position>("/school/tracking/trips/" + id + "/status").catch(fail);
      }, 120000);
      ws = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/ws/school/trips/" +
          id,
      );
      ws.onmessage = (e) => {
        if (current) setPosition(JSON.parse(e.data));
      };
      ws.onclose = () => {
        if (current) {
          setPosition(null);
          retry = setTimeout(() => open(id).catch(fail), 1000);
        }
      };
    }
    function fail(e: Error) {
      if (current) {
        setError(e.message);
        setPosition(null);
      }
    }
    async function load() {
      let id = sessionStorage.getItem("school-trip");
      if (token) {
        const r = await api<{ trip_id: string }>("/school/tracking/exchange", {
          method: "POST",
          body: JSON.stringify({ token }),
        });
        id = r.trip_id;
        sessionStorage.setItem("school-trip", id);
      }
      if (!id)
        throw Error(
          "Open the private link from your school WhatsApp conversation.",
        );
      await open(id);
    }
    load().catch(fail);
    return () => {
      current = false;
      ws?.close();
      clearTimeout(retry);
      clearInterval(refresh);
    };
  }, []);
  return (
    <>
      <Header lang={lang} toggle={toggle} />
      <main className="wrap narrow">
        <section className="panel">
          <h1>{t("School bus tracking", "സ്കൂൾ ബസ് ട്രാക്കിംഗ്")}</h1>
          {error ? (
            <p role="alert">{error}</p>
          ) : position ? (
            <>
              <div className="spread">
                <h2>{position.label}</h2>
                <State value={position.status} lang={lang} />
              </div>
              <p>
                {t("Assigned stop", "നിങ്ങളുടെ സ്റ്റോപ്പ്")} ·{" "}
                {lang === "en" ? position.stop : position.stop_ml}
              </p>
              <p>
                {position.eta_seconds != null
                  ? "~" +
                    Math.ceil(position.eta_seconds / 60) +
                    " " +
                    t("min", "മിനിറ്റ്")
                  : t("ETA unavailable", "സമയം ലഭ്യമല്ല")}
              </p>
              {position.last_updated_at && (
                <small>
                  {new Date(position.last_updated_at).toLocaleTimeString()} ·{" "}
                  {position.latitude?.toFixed(5)},{" "}
                  {position.longitude?.toFixed(5)}
                </small>
              )}
            </>
          ) : (
            <p>{t("Opening private link…", "ലിങ്ക് തുറക്കുന്നു…")}</p>
          )}
        </section>
      </main>
    </>
  );
}
