import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

function formatDateLabel(rawDate) {
  const date = new Date(rawDate);
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function formatTooltipDate(rawDate) {
  const date = new Date(rawDate);
  return date.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function formatUsd(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(value);
}

export default function TrendChart({ points, symbol }) {
  const gradientId = `trendGradient-${symbol}`;
  const glowGradientId = `trendGlow-${symbol}`;

  return (
    <div className="trend-chart-wrap">
      <ResponsiveContainer width="100%" height={330}>
        <AreaChart data={points} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="rgba(32, 144, 244, 0.45)" />
              <stop offset="95%" stopColor="rgba(32, 144, 244, 0.04)" />
            </linearGradient>
            <linearGradient id={glowGradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="rgba(8, 75, 165, 0.22)" />
              <stop offset="100%" stopColor="rgba(8, 75, 165, 0)" />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 5" stroke="rgba(84, 106, 130, 0.24)" />
          <XAxis
            dataKey="date"
            tickFormatter={formatDateLabel}
            minTickGap={40}
            tick={{ fill: "#4f6176", fontSize: 12 }}
            axisLine={{ stroke: "rgba(84, 106, 130, 0.42)" }}
            tickLine={false}
          />
          <YAxis
            tickFormatter={(value) => `$${Number(value).toFixed(0)}`}
            tick={{ fill: "#4f6176", fontSize: 12 }}
            axisLine={{ stroke: "rgba(84, 106, 130, 0.42)" }}
            tickLine={false}
            width={70}
          />
          <Tooltip
            contentStyle={{
              background: "rgba(255, 255, 255, 0.95)",
              border: "1px solid rgba(64, 92, 123, 0.22)",
              borderRadius: "10px",
              color: "#1f3146",
              boxShadow: "0 16px 34px rgba(21, 37, 58, 0.18)",
            }}
            formatter={(value) => formatUsd(Number(value))}
            labelFormatter={formatTooltipDate}
          />
          <Area
            type="monotone"
            dataKey="close"
            stroke="#0c5db8"
            strokeWidth={2.4}
            fill={`url(#${glowGradientId})`}
            activeDot={{ r: 4, strokeWidth: 1, stroke: "#ffffff", fill: "#0c5db8" }}
          />
          <Area
            type="monotone"
            dataKey="close"
            stroke="none"
            strokeWidth={0}
            fill={`url(#${gradientId})`}
            activeDot={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
