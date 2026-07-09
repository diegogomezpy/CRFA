import { useTranslation } from "react-i18next";
import {
  Area, CartesianGrid, ComposedChart, Legend, Line,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import type { PercentileBand } from "../api/client";

/** Today's curve against its own historical envelope: shaded p5–p95 and p25–p75
 *  bands, the median, and the latest curve. Answers "where are we vs history?". */
export default function PercentileBandChart({ bands, height = 340 }: {
  bands: PercentileBand[]; height?: number;
}) {
  const { t } = useTranslation();
  if (bands.length === 0) return <p className="muted">{t("chart.noData")}</p>;

  const data = bands.map((b) => ({
    tenor: b.tenor,
    band95: [b.p5, b.p95] as [number, number],
    band50: [b.p25, b.p75] as [number, number],
    p50: b.p50,
    latest: b.latest,
  }));

  return (
    <ResponsiveContainer width="100%" height={height}>
      <ComposedChart data={data} margin={{ top: 8, right: 24, bottom: 24, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
        <XAxis dataKey="tenor" type="number" domain={["dataMin", "dataMax"]}
               tickFormatter={(v) => `${Number(v).toFixed(1)}y`} />
        <YAxis domain={["auto", "auto"]} tickFormatter={(v) => Number(v).toFixed(1)}
               label={{ value: t("chart.rate"), angle: -90, position: "insideLeft" }} />
        <Tooltip formatter={(v, name) => [
          Array.isArray(v) ? `${v[0].toFixed(2)}–${v[1].toFixed(2)}%` : `${Number(v).toFixed(2)}%`,
          name]}
          labelFormatter={(v) => `${t("chart.tenor")}: ${Number(v).toFixed(2)}`} />
        <Legend />
        <Area dataKey="band95" name={t("an.band95")} stroke="none"
              fill="#2d6cdf" fillOpacity={0.12} isAnimationActive={false} />
        <Area dataKey="band50" name={t("an.band50")} stroke="none"
              fill="#2d6cdf" fillOpacity={0.22} isAnimationActive={false} />
        <Line dataKey="p50" name={t("an.median")} stroke="#7b8794"
              strokeDasharray="5 4" dot={false} strokeWidth={1.5} isAnimationActive={false} />
        <Line dataKey="latest" name={t("an.latest")} stroke="#d64545"
              dot={{ r: 3 }} strokeWidth={2.5} isAnimationActive={false} connectNulls />
      </ComposedChart>
    </ResponsiveContainer>
  );
}
