import type { Stop } from "@transit/web-ui/client";

export function Diagram({
  stops,
  ml = false,
  latitude,
  longitude,
}: {
  stops: Stop[];
  ml?: boolean;
  latitude?: number | null;
  longitude?: number | null;
}) {
  if (stops.length < 2) return null;
  const xs = stops.map((s) => s.longitude),
    ys = stops.map((s) => s.latitude);
  const minX = Math.min(...xs),
    maxX = Math.max(...xs),
    minY = Math.min(...ys),
    maxY = Math.max(...ys);
  const x = (v: number) => 62 + ((v - minX) / (maxX - minX || 1)) * 284,
    y = (v: number) => 126 - ((v - minY) / (maxY - minY || 1)) * 85;
  const points = stops.map((s) => [x(s.longitude), y(s.latitude)]);
  return (
    <svg
      className="schematic"
      viewBox="0 0 410 166"
      role="img"
      aria-label={ml ? "റൂട്ട് രേഖാചിത്രം" : "Schematic of route stops"}
    >
      <defs>
        <pattern id="grid" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="3" cy="3" r="1.2" fill="#62928d" />
        </pattern>
      </defs>
      <rect width="410" height="166" rx="12" fill="url(#grid)" opacity=".48" />
      <polyline
        points={points.map((p) => p.join(",")).join(" ")}
        fill="none"
        stroke="#ffad72"
        strokeWidth="6"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      {stops.map((s, i) => (
        <g key={s.id}>
          <circle
            cx={points[i][0]}
            cy={points[i][1]}
            r="7"
            stroke="#ffad72"
            fill="#0c373a"
            strokeWidth="4"
          />
          <text
            textAnchor="middle"
            x={points[i][0]}
            y={points[i][1] + (i % 2 ? 22 : -15)}
          >
            {ml ? s.name_ml : s.name}
          </text>
        </g>
      ))}
      {latitude != null && longitude != null && (
        <circle
          cx={x(longitude)}
          cy={y(latitude)}
          r="7"
          fill="#a3f3e4"
          stroke="#0c373a"
          strokeWidth="3"
        >
          <title>Bus GPS</title>
        </circle>
      )}
    </svg>
  );
}
