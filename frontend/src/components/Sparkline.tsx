/** Tiny SVG line chart of the last readings, with the alert threshold as a dashed line. */
export default function Sparkline({
  values,
  threshold,
  width = 160,
  height = 36,
}: {
  values: number[];
  threshold?: number;
  width?: number;
  height?: number;
}) {
  if (values.length < 2) return <div style={{ width, height }} className="text-xs text-slate-300" />;

  const all = threshold === undefined ? values : [...values, threshold];
  const min = Math.min(...all);
  const max = Math.max(...all);
  const span = max - min || 1;
  const y = (v: number) => height - 2 - ((v - min) / span) * (height - 4);
  const x = (i: number) => (i / (values.length - 1)) * width;
  const points = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const breached = threshold !== undefined && values[values.length - 1] > threshold;

  return (
    <svg width={width} height={height} className="overflow-visible" aria-hidden>
      {threshold !== undefined && (
        <line
          x1={0}
          x2={width}
          y1={y(threshold)}
          y2={y(threshold)}
          stroke="#f87171"
          strokeDasharray="3 3"
          strokeWidth={1}
        />
      )}
      <polyline points={points} fill="none" stroke={breached ? "#dc2626" : "#6366f1"} strokeWidth={1.5} />
    </svg>
  );
}
