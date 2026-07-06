import { useTranslation } from "react-i18next";
import {
  CartesianGrid, Legend, Line, LineChart, ReferenceDot,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import type { ChartPoint } from "../api/client";

export interface Series {
  key: string;
  name: string;
  color: string;
  data: ChartPoint[];
}

interface Props {
  series: Series[];
  bondPosition?: { tenor_years: number; ytm_pct: number } | null;
  height?: number;
}

/** Recharts line chart: tenor (x) vs rate % (y), one line per series, optional
 *  instrument-position marker. Series are merged by tenor into shared rows. */
export default function CurveChart({ series, bondPosition, height = 340 }: Props) {
  const { t } = useTranslation();

  const nonEmpty = series.filter((s) => s.data.length > 0);
  if (nonEmpty.length === 0) {
    return <p className="muted">{t("chart.noData")}</p>;
  }

  const tenors = Array.from(
    new Set(nonEmpty.flatMap((s) => s.data.map((p) => p.tenor_years))),
  ).sort((a, b) => a - b);

  const rows = tenors.map((tenor) => {
    const row: Record<string, number> = { tenor };
    for (const s of nonEmpty) {
      const pt = s.data.find((p) => p.tenor_years === tenor);
      if (pt) row[s.key] = pt.rate_pct;
    }
    return row;
  });

  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={rows} margin={{ top: 8, right: 24, bottom: 24, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
        <XAxis
          dataKey="tenor" type="number" domain={["dataMin", "dataMax"]}
          tickFormatter={(v) => v.toFixed(1)}
          label={{ value: t("chart.tenor"), position: "insideBottom", offset: -12 }}
        />
        <YAxis
          domain={["auto", "auto"]} tickFormatter={(v) => v.toFixed(1)}
          label={{ value: t("chart.rate"), angle: -90, position: "insideLeft" }}
        />
        <Tooltip
          formatter={(v, name) => [`${Number(v).toFixed(2)}%`, name]}
          labelFormatter={(v) => `${t("chart.tenor")}: ${Number(v).toFixed(2)}`}
        />
        <Legend />
        {nonEmpty.map((s) => (
          <Line
            key={s.key} type="monotone" dataKey={s.key} name={s.name}
            stroke={s.color} dot={false} strokeWidth={2} connectNulls
            isAnimationActive={false}
          />
        ))}
        {bondPosition && (
          <ReferenceDot
            x={bondPosition.tenor_years} y={bondPosition.ytm_pct}
            r={6} fill="#d64545" stroke="#fff" strokeWidth={1.5}
            label={{ value: t("chart.bondPosition"), position: "top", fontSize: 11 }}
          />
        )}
      </LineChart>
    </ResponsiveContainer>
  );
}
