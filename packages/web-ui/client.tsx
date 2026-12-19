"use client";
import { useEffect, useState } from "react";

export type Lang = "en" | "ml";
export function useLanguage() {
  const [lang, set] = useState<Lang>("en");
  useEffect(() => {
    if (localStorage.getItem("transit-lang") === "ml") set("ml");
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  return {
    lang,
    t: (en: string, ml: string) => (lang === "en" ? en : ml),
    toggle: () => {
      const next = lang === "en" ? "ml" : "en";
      set(next);
      localStorage.setItem("transit-lang", next);
    },
  };
}
export function Brand() {
  return (
    <a className="brand" href="/" aria-label="Codeless Transit">
      <span className="mark" aria-hidden="true">
        ↗
      </span>
      Codeless <b>Transit</b>
    </a>
  );
}
export function Header({
  admin,
  lang,
  toggle,
}: {
  admin?: boolean;
  lang: Lang;
  toggle: () => void;
}) {
  return (
    <header>
      <div className="wrap nav">
        <Brand />
        <nav aria-label="Main navigation">
          <a href="/" aria-current={!admin ? "page" : undefined}>
            {lang === "en" ? "Passenger board" : "യാത്രക്കാരുടെ ബോർഡ്"}
          </a>
          <a href="/admin" aria-current={admin ? "page" : undefined}>
            {lang === "en" ? "Fleet console" : "ഫ്ലീറ്റ് കൺസോൾ"}
          </a>
          <button className="language" onClick={toggle}>
            {lang === "en" ? "മലയാളം" : "English"}
          </button>
        </nav>
      </div>
    </header>
  );
}
export function State({ value, lang = "en" }: { value: string; lang?: Lang }) {
  const names: Record<string, [string, string]> = {
    LIVE: ["Live", "തത്സമയം"],
    DELAYED: ["Delayed GPS", "GPS വൈകുന്നു"],
    OFFLINE: ["GPS offline", "GPS ഓഫ്‌ലൈൻ"],
    UNKNOWN: ["Awaiting GPS", "GPS കാത്തിരിക്കുന്നു"],
    SCHEDULED: ["Scheduled", "ഷെഡ്യൂൾ ചെയ്തു"],
    IDLE: ["Off duty", "സർവീസിലില്ല"],
  };
  return (
    <span className={"state " + value.toLowerCase()}>
      {names[value]?.[lang === "en" ? 0 : 1] ?? value}
    </span>
  );
}
export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const res = await fetch("/api/v1" + path, {
    cache: "no-store",
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.message ?? "Network request failed");
  }
  return res.json();
}
export type Stop = {
  id: string;
  name: string;
  name_ml: string;
  locality?: string;
  longitude: number;
  latitude: number;
  passed?: boolean;
  eta_seconds?: number | null;
};
export type Service = {
  service_id: string;
  name: string;
  public_ref: string;
  operator: string;
  label: string;
  direction: string;
  departure: string;
  status: string;
  trip_id: string | null;
};
export type Trip = {
  stale: boolean;
  position: { latitude: number; longitude: number } | null;
  coordinates:[number,number][];
  route: string;
  label: string;
  status: string;
  confidence: string;
  stops: Stop[];
  last_updated_at: string | null;
  latitude: number | null;
  longitude: number | null;
};
export function localTime(time: string) {
  return time.slice(0, 5);
}
