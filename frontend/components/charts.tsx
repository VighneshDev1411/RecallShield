type Bar = { label: string; value: number | null; low?: number | null; high?: number | null; note?: string };

export function BarChart({ title, unit, bars, max }: { title: string; unit: string; bars: Bar[]; max?: number }) {
  const width = 640;
  const rowHeight = 28;
  const labelWidth = 190;
  const chartWidth = width - labelWidth - 70;
  const finite = bars.flatMap((b) => [b.value, b.high]).filter((v): v is number => typeof v === "number" && Number.isFinite(v));
  const scaleMax = max ?? Math.max(1e-9, ...finite);
  const height = bars.length * rowHeight + 30;
  const x = (value: number) => labelWidth + (Math.max(0, value) / scaleMax) * chartWidth;
  return (
    <figure className="space-y-2">
      <figcaption className="text-sm font-medium">{title} <span className="font-normal text-ink-500">({unit})</span></figcaption>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${title} bar chart`} className="w-full max-w-3xl">
        <line x1={labelWidth} x2={labelWidth} y1={0} y2={height - 24} stroke="#c9d2de" />
        {[0, 0.25, 0.5, 0.75, 1].map((fraction) => (
          <g key={fraction}>
            <line x1={x(scaleMax * fraction)} x2={x(scaleMax * fraction)} y1={0} y2={height - 24} stroke="#eef1f5" />
            <text x={x(scaleMax * fraction)} y={height - 8} textAnchor="middle" fontSize="10" fill="#5f6f85">
              {(scaleMax * fraction).toFixed(scaleMax < 2 ? 2 : 0)}
            </text>
          </g>
        ))}
        {bars.map((bar, index) => {
          const y = index * rowHeight + 6;
          return (
            <g key={bar.label}>
              <text x={labelWidth - 8} y={y + 13} textAnchor="end" fontSize="11" fill="#12203a">{bar.label}</text>
              {typeof bar.value === "number" ? (
                <>
                  <rect x={labelWidth} y={y} width={Math.max(1, x(bar.value) - labelWidth)} height={18} fill="#33405a" rx={2} />
                  {typeof bar.low === "number" && typeof bar.high === "number" ? (
                    <line x1={x(bar.low)} x2={x(bar.high)} y1={y + 9} y2={y + 9} stroke="#d4511b" strokeWidth={2} />
                  ) : null}
                  <text x={x(Math.max(bar.value, bar.high ?? bar.value)) + 6} y={y + 13} fontSize="11" fill="#12203a">
                    {bar.value.toFixed(3)}{bar.note ? ` ${bar.note}` : ""}
                  </text>
                </>
              ) : (
                <text x={labelWidth + 6} y={y + 13} fontSize="11" fill="#8393a8">not applicable</text>
              )}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

type Point = { x: number; y: number; label: string; series?: string };

export function ScatterChart({ title, xLabel, yLabel, points }: { title: string; xLabel: string; yLabel: string; points: Point[] }) {
  const width = 640;
  const height = 320;
  const pad = { left: 60, right: 20, top: 16, bottom: 44 };
  if (!points.length) return null;
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const xMin = Math.min(...xs);
  const xMax = Math.max(...xs);
  const yMin = Math.min(0, ...ys);
  const yMax = Math.max(1e-9, ...ys);
  const sx = (v: number) => pad.left + ((v - xMin) / Math.max(1e-9, xMax - xMin)) * (width - pad.left - pad.right);
  const sy = (v: number) => height - pad.bottom - ((v - yMin) / Math.max(1e-9, yMax - yMin)) * (height - pad.top - pad.bottom);
  const series = [...new Set(points.map((p) => p.series ?? ""))];
  const palette = ["#33405a", "#d4511b", "#5f6f85", "#8a310b", "#8393a8"];
  return (
    <figure className="space-y-2">
      <figcaption className="text-sm font-medium">{title}</figcaption>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${title} scatter plot`} className="w-full max-w-3xl">
        <line x1={pad.left} x2={width - pad.right} y1={height - pad.bottom} y2={height - pad.bottom} stroke="#c9d2de" />
        <line x1={pad.left} x2={pad.left} y1={pad.top} y2={height - pad.bottom} stroke="#c9d2de" />
        <text x={width / 2} y={height - 8} textAnchor="middle" fontSize="11" fill="#5f6f85">{xLabel}</text>
        <text x={14} y={height / 2} textAnchor="middle" fontSize="11" fill="#5f6f85" transform={`rotate(-90 14 ${height / 2})`}>{yLabel}</text>
        {[xMin, (xMin + xMax) / 2, xMax].map((tick) => (
          <text key={`x${tick}`} x={sx(tick)} y={height - pad.bottom + 14} textAnchor="middle" fontSize="10" fill="#5f6f85">{tick.toFixed(tick < 10 ? 2 : 0)}</text>
        ))}
        {[yMin, (yMin + yMax) / 2, yMax].map((tick) => (
          <text key={`y${tick}`} x={pad.left - 6} y={sy(tick) + 3} textAnchor="end" fontSize="10" fill="#5f6f85">{tick.toFixed(tick < 10 ? 3 : 0)}</text>
        ))}
        {points.map((point, index) => (
          <g key={`${point.label}-${index}`}>
            <circle cx={sx(point.x)} cy={sy(point.y)} r={4} fill={palette[series.indexOf(point.series ?? "") % palette.length]} />
            <text x={sx(point.x) + 6} y={sy(point.y) - 6} fontSize="9" fill="#33405a">{point.label}</text>
          </g>
        ))}
      </svg>
      {series.length > 1 ? (
        <ul className="flex flex-wrap gap-3 text-xs">
          {series.map((name, index) => (
            <li key={name} className="flex items-center gap-1">
              <span aria-hidden="true" className="inline-block h-2 w-2 rounded-full" style={{ background: palette[index % palette.length] }} />
              {name}
            </li>
          ))}
        </ul>
      ) : null}
    </figure>
  );
}
