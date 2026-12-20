"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Lang } from "@transit/web-ui/client";
import "maplibre-gl/dist/maplibre-gl.css";

type Point = [number, number];
type Stop = {
  id: string;
  name?: string;
  longitude?: number;
  latitude?: number;
};

function RouteBasemap({ line, stops }: { line: Point[]; stops: Stop[] }) {
  const node = useRef<HTMLDivElement>(null);
  const [style, setStyle] = useState("");
  const [ready, setReady] = useState(false);
  // Form changes can recreate the stops array without changing its geometry.
  const positions = JSON.stringify(stops.map((s) => [s.longitude, s.latitude]));
  useEffect(() => {
    api<{ map_style: string }>("/public/links")
      .then((links) => setStyle(links.map_style))
      .catch(() => {});
  }, []);
  useEffect(() => {
    if (!style) return;
    let active = true;
    let map: import("maplibre-gl").Map | undefined;
    setReady(false);
    import("maplibre-gl")
      .then((gl) => {
        if (!active || !node.current) return;
        // Emit a same-origin worker asset with the correct Next.js base path.
        gl.setWorkerUrl(
          new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url)
            .href,
        );
        const bounds = new gl.LngLatBounds();
        line.forEach((p) => bounds.extend(p));
        const points: Point[] = JSON.parse(positions);
        points.forEach(([x, y]) => {
          if (x != null && y != null) bounds.extend([x, y]);
        });
        const m = new gl.Map({
          container: node.current,
          style,
          bounds,
          fitBoundsOptions: { padding: 38, maxZoom: 16 },
          scrollZoom: false,
        });
        map = m;
        m.on("load", () => {
          if (!active) return;
          m.addSource("draft", {
            type: "geojson",
            data: { type: "LineString", coordinates: line },
          });
          m.addLayer({
            id: "draft-line",
            type: "line",
            source: "draft",
            paint: { "line-color": "#156451", "line-width": 5 },
          });
          points.forEach(([x, y], i) => {
            if (x == null || y == null) return;
            const dot = document.createElement("span");
            dot.textContent = String(i + 1);
            dot.style.cssText =
              "background:#193d36;color:white;border:2px solid white;border-radius:50%;padding:3px;min-width:24px;text-align:center;font-weight:700";
            new gl.Marker({ element: dot }).setLngLat([x, y]).addTo(m);
          });
          setReady(true);
        });
      })
      .catch(() => {
        if (active) setReady(false);
      });
    return () => {
      active = false;
      map?.remove();
    };
  }, [style, line, positions]);
  return (
    <div
      ref={node}
      aria-hidden="true"
      style={{
        position: "absolute",
        inset: 0,
        visibility: ready ? "visible" : "hidden",
      }}
    />
  );
}

export function readLine(value: unknown): Point[] | null {
  if (value && typeof value === "object" && "type" in value) {
    if (value.type === "Feature" && "geometry" in value)
      return readLine(value.geometry);
    if (
      value.type === "FeatureCollection" &&
      "features" in value &&
      Array.isArray(value.features) &&
      value.features.length === 1
    )
      return readLine(value.features[0]);
    if (value.type === "LineString" && "coordinates" in value)
      return readLine(value.coordinates);
    return null;
  }
  if (!Array.isArray(value) || value.length < 2 || value.length > 10000)
    return null;
  const line: Point[] = [];
  for (const point of value) {
    if (!Array.isArray(point) || point.length < 2) return null;
    const [x, y] = point;
    if (
      !Number.isFinite(x) ||
      !Number.isFinite(y) ||
      Math.abs(x) > 180 ||
      Math.abs(y) > 90
    )
      return null;
    line.push([x, y]);
  }
  return line;
}

export default function RouteGeometry({
  value,
  change,
  stops,
  lang,
}: {
  value: string;
  change: (value: string) => void;
  stops: Stop[];
  lang: Lang;
}) {
  const t = (en: string, ml: string) => (lang === "en" ? en : ml);
  const errorText = t(
    "Use a single GeoJSON LineString with 2–10,000 valid longitude/latitude points.",
    "ശരിയായ 2–10,000 രേഖാംശം/അക്ഷാംശം പോയിന്റുകൾ ഉള്ള ഒരു GeoJSON LineString നൽകുക.",
  );
  const line = useMemo(() => {
    try {
      return readLine(JSON.parse(value));
    } catch {
      return null;
    }
  }, [value]);
  const input = useRef<HTMLTextAreaElement>(null);
  const [error, setError] = useState("");
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    input.current?.setCustomValidity(value && !line ? errorText : "");
  }, [line, value, errorText]);
  useEffect(() => {
    const node = canvas.current;
    if (!line || !node) return;
    const ctx = node.getContext("2d");
    if (!ctx) return;
    const locations = stops.filter(
      (s): s is Stop & { latitude: number; longitude: number } =>
        typeof s.latitude === "number" && typeof s.longitude === "number",
    );
    const points: Point[] = [
      ...line,
      ...locations.map(
        ({ longitude, latitude }): Point => [longitude, latitude],
      ),
    ];
    const xs = points.map((p) => p[0]),
      ys = points.map((p) => p[1]);
    const minX = Math.min(...xs),
      minY = Math.min(...ys),
      maxY = Math.max(...ys);
    const aspect = Math.max(0.01, Math.cos(((minY + maxY) * Math.PI) / 360));
    const width = (Math.max(...xs) - minX) * aspect,
      height = maxY - minY;
    const scale = Math.min(
      (node.width - 70) / Math.max(width, 0.000001),
      (node.height - 60) / Math.max(height, 0.000001),
    );
    const xy = ([x, y]: Point): Point => [
      (node.width - width * scale) / 2 + (x - minX) * aspect * scale,
      (node.height - height * scale) / 2 + (maxY - y) * scale,
    ];
    ctx.fillStyle = "#eef4ef";
    ctx.fillRect(0, 0, node.width, node.height);
    ctx.strokeStyle = "#25725a";
    ctx.lineWidth = 4;
    ctx.lineJoin = "round";
    ctx.beginPath();
    line.forEach((p, i) => {
      const [x, y] = xy(p);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    locations.forEach((p, i) => {
      const [x, y] = xy([p.longitude, p.latitude]);
      ctx.beginPath();
      ctx.arc(x, y, 6, 0, 2 * Math.PI);
      ctx.fillStyle = "#193d36";
      ctx.fill();
      ctx.font = "bold 15px sans-serif";
      ctx.fillText(String(i + 1), x + 8, y - 5);
    });
  }, [line, stops]);
  return (
    <>
      <label className="field">
        {t("Import verified GeoJSON", "പരിശോധിച്ച GeoJSON ഇറക്കുമതി ചെയ്യുക")}
        <input
          type="file"
          accept=".geojson,.json,application/geo+json,application/json"
          onChange={async (e) => {
            const file = e.currentTarget.files?.[0];
            e.currentTarget.value = "";
            if (!file) return;
            try {
              if (file.size > 2_000_000)
                throw Error(
                  t(
                    "Use a file smaller than 2 MB.",
                    "2 MB-യിൽ താഴെയുള്ള ഫയൽ നൽകുക.",
                  ),
                );
              let points: Point[] | null = null;
              try {
                points = readLine(JSON.parse(await file.text()));
              } catch {
                /* Show the same format error for invalid JSON. */
              }
              if (!points) throw Error(errorText);
              change(JSON.stringify(points));
              setError("");
            } catch (err) {
              setError((err as Error).message);
            }
          }}
        />
      </label>
      {error && <p role="alert">{error}</p>}
      <label className="field">
        {t(
          "Road coordinates [longitude, latitude] in travel order",
          "റോഡ് പോയിന്റുകൾ [രേഖാംശം, അക്ഷാംശം]",
        )}
        <textarea
          ref={input}
          name="coordinates"
          required
          rows={4}
          value={value}
          onChange={(e) => {
            change(e.target.value);
            setError("");
          }}
          placeholder="[[76.229,10.523],[76.2205,10.525]]"
        />
      </label>
      {line && (
        <figure style={{ margin: 0 }}>
          <div
            role="img"
            aria-label={t(
              "Route geometry and ordered stops",
              "റൂട്ടും ക്രമത്തിലുള്ള സ്റ്റോപ്പുകളും",
            )}
            style={{ position: "relative" }}
          >
            <canvas
              ref={canvas}
              width={640}
              height={240}
              style={{ display: "block", width: "100%", height: "auto" }}
            />
            <RouteBasemap line={line} stops={stops} />
          </div>
          <figcaption>
            {line.length} {t("road points", "റോഡ് പോയിന്റുകൾ")} · {stops.length}{" "}
            {t("stop occurrences", "സ്റ്റോപ്പുകൾ")}
          </figcaption>
        </figure>
      )}
    </>
  );
}
