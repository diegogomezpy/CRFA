import { useTranslation } from "react-i18next";
import {
  CartesianGrid, Legend, Line, LineChart, ReferenceDot,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import type { PriceYieldPoint } from "../api/client";

interface Props {
  points: PriceYieldPoint[];
  currentYieldPct: number;
  currentPrice: number;
  height?: number;
}

/** Price vs yield: the actual (convex) price curve and the straight
 *  modified-duration approximation. The gap between them is convexity. */
export default function PriceYieldChart({ points, currentYieldPct, currentPrice, height = 300 }: Props) {
  const { t } = useTranslation();
  if (points.length === 0) return null;

  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={points} margin={{ top: 8, right: 24, bottom: 24, left: 8 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
        <XAxis
          dataKey="yield_pct" type="number" domain={["dataMin", "dataMax"]}
          tickFormatter={(v) => `${Number(v).toFixed(1)}`}
          label={{ value: t("py.yield"), position: "insideBottom", offset: -12 }}
        />
        <YAxis
          domain={["auto", "auto"]} tickFormatter={(v) => Number(v).toFixed(0)}
          label={{ value: t("py.price"), angle: -90, position: "insideLeft" }}
        />
        <Tooltip
          formatter={(v, name) => [Number(v).toFixed(2), name]}
          labelFormatter={(v) => `${t("py.yield")}: ${Number(v).toFixed(2)}%`}
        />
        <Legend />
        <Line type="monotone" dataKey="price_per_100" name={t("py.actual")}
              stroke="#2d6cdf" strokeWidth={2.5} dot={false} isAnimationActive={false} />
        <Line type="monotone" dataKey="duration_line_per_100" name={t("py.durationLine")}
              stroke="#e0674f" strokeWidth={1.5} strokeDasharray="6 4" dot={false}
              isAnimationActive={false} />
        <ReferenceDot x={currentYieldPct} y={currentPrice} r={5}
                      fill="#1d7a2c" stroke="#fff" strokeWidth={1.5}
                      label={{ value: t("py.current"), position: "top", fontSize: 11 }} />
      </LineChart>
    </ResponsiveContainer>
  );
}
