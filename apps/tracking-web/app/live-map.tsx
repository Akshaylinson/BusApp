"use client";
import { useEffect, useRef, useState } from "react";
import type { Map as TransitMap, Marker } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
export default function LiveMap({
  style,
  coordinates,
  latitude,
  longitude,
}: {
  style: string;
  coordinates: [number, number][];
  latitude: number | null;
  longitude: number | null;
}) {
  const node = useRef<HTMLDivElement>(null),
    m = useRef<TransitMap | null>(null),
    marker = useRef<Marker | null>(null),
    markerClass = useRef<typeof Marker | null>(null),
    latest = useRef({ latitude, longitude });
  const [failed, fail] = useState(false);
  const shape = JSON.stringify(coordinates);
  latest.current = { latitude, longitude };
  useEffect(() => {
    if (!node.current || !style) return;
    let active = true;
    fail(false);
    import("maplibre-gl")
      .then((gl) => {
        if (!active || !node.current) return;
        // Emit a same-origin worker asset with the correct Next.js base path.
        gl.setWorkerUrl(
          new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url)
            .href,
        );
        const points = JSON.parse(shape) as [number, number][],
          bounds = new gl.LngLatBounds();
        points.forEach((p) => bounds.extend(p));
        const map = new gl.Map({
          container: node.current,
          style,
          bounds,
          fitBoundsOptions: { padding: 36 },
        });
        m.current = map;
        markerClass.current = gl.Marker;
        map.on("load", () => {
          map.addSource("line", {
            type: "geojson",
            data: {
              type: "Feature",
              properties: {},
              geometry: { type: "LineString", coordinates: points },
            },
          });
          map.addLayer({
            id: "route",
            type: "line",
            source: "line",
            paint: { "line-color": "#156451", "line-width": 5 },
          });
          const { latitude: y, longitude: x } = latest.current;
          if (y != null && x != null && !marker.current)
            marker.current = new gl.Marker({ color: "#bc571c" })
              .setLngLat([x, y])
              .addTo(map);
        });
        map.on("error", () => {
          if (active) fail(true);
        });
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
      marker.current?.remove();
      marker.current = null;
      m.current?.remove();
      m.current = null;
    };
  }, [style, shape]);
  useEffect(() => {
    if (latitude == null || longitude == null) {
      marker.current?.remove();
      marker.current = null;
      return;
    }
    if (marker.current) {
      marker.current.setLngLat([longitude, latitude]);
      return;
    }
    if (markerClass.current && m.current?.loaded()) {
      marker.current = new markerClass.current({ color: "#bc571c" })
        .setLngLat([longitude, latitude])
        .addTo(m.current);
    }
  }, [latitude, longitude]);
  return (
    <div
      aria-label="Live bus map"
      ref={node}
      style={{ height: failed ? 0 : 280, overflow: "hidden" }}
    />
  );
}
