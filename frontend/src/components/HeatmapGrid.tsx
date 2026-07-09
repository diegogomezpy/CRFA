/** Reusable SVG heatmap grid. Used for the tenor×time rate heatmap (sequential)
 *  and the tenor×tenor correlation matrix (diverging). Wide grids scroll. */

function hexRgb(h: string): [number, number, number] {
  const s = h.replace("#", "");
  return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)];
}
function mix(c1: string, c2: string, t: number): string {
  const a = hexRgb(c1), b = hexRgb(c2);
  const r = (i: number) => Math.round(a[i] + (b[i] - a[i]) * t);
  return `rgb(${r(0)},${r(1)},${r(2)})`;
}
// Spectral sequential: blue -> yellow -> red.
function seqColor(t: number): string {
  const c = Math.max(0, Math.min(1, t));
  return c < 0.5 ? mix("#2c7bb6", "#ffffbf", c * 2) : mix("#ffffbf", "#d7191c", (c - 0.5) * 2);
}
// Diverging: red (neg) -> white (0) -> blue (pos), for correlations in [-1, 1].
function divColor(v: number): string {
  return v < 0 ? mix("#ffffff", "#b2182b", -v) : mix("#ffffff", "#2166ac", v);
}
function robust(z: (number | null)[][]): [number, number] {
  const vals = z.flat().filter((v): v is number => v !== null).sort((a, b) => a - b);
  if (!vals.length) return [0, 1];
  const q = (p: number) => vals[Math.min(vals.length - 1, Math.floor(p * (vals.length - 1)))];
  return [q(0.02), q(0.98)];
}

interface Props {
  rowLabels: string[];
  colLabels: string[];
  z: (number | null)[][];        // [row][col]
  kind: "sequential" | "diverging";
  unit?: string;
  cellW?: number;
  cellH?: number;
  colLabelEvery?: number;
}

export default function HeatmapGrid({
  rowLabels, colLabels, z, kind, unit = "", cellW = 12, cellH = 26, colLabelEvery,
}: Props) {
  const LEFT = 54, BOTTOM = 46, TOP = 4;
  const W = LEFT + colLabels.length * cellW;
  const H = TOP + rowLabels.length * cellH + BOTTOM;
  const [lo, hi] = kind === "sequential" ? robust(z) : [-1, 1];
  const span = hi - lo || 1;
  const every = colLabelEvery ?? Math.max(1, Math.round(colLabels.length / 14));

  const color = (v: number) =>
    kind === "sequential" ? seqColor((v - lo) / span) : divColor(v);

  return (
    <div style={{ overflowX: "auto" }}>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H}
           style={{ maxWidth: "none", fontFamily: "inherit" }}>
        {rowLabels.map((rl, i) => (
          <text key={`r${i}`} x={LEFT - 6} y={TOP + i * cellH + cellH / 2 + 4}
                textAnchor="end" fontSize={11} fill="var(--text)">{rl}</text>
        ))}
        {colLabels.map((cl, j) => (j % every === 0) && (
          <text key={`c${j}`} x={LEFT + j * cellW + cellW / 2} y={H - BOTTOM + 16}
                textAnchor="end" fontSize={10} fill="var(--text)"
                transform={`rotate(-45 ${LEFT + j * cellW + cellW / 2} ${H - BOTTOM + 16})`}>
            {cl}
          </text>
        ))}
        {z.map((row, i) => row.map((v, j) => (
          <rect key={`${i}-${j}`} x={LEFT + j * cellW} y={TOP + i * cellH}
                width={cellW - 0.5} height={cellH - 0.5}
                fill={v === null ? "var(--border)" : color(v)}>
            <title>{`${rowLabels[i]} · ${colLabels[j]}: ${v === null ? "—" : v.toFixed(2) + unit}`}</title>
          </rect>
        )))}
      </svg>
    </div>
  );
}
