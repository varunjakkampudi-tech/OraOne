import { memo } from "react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from "recharts";

type TrendPoint = { day: string; conversations: number; resolved: number };

export default memo(function PerformanceChart({ data }: { data: TrendPoint[] }) {
  const totalConversations = data.reduce((sum, point) => sum + point.conversations, 0);
  const totalResolved = data.reduce((sum, point) => sum + point.resolved, 0);
  return (
    <>
      <div className="sr-only">
        <p>
          Conversation trend: {totalConversations} conversations, {totalResolved} resolved across{" "}
          {data.length} days.
        </p>
        <table>
          <caption>Conversations and resolved conversations by day</caption>
          <thead>
            <tr>
              <th scope="col">Day</th>
              <th scope="col">Conversations</th>
              <th scope="col">Resolved</th>
            </tr>
          </thead>
          <tbody>
            {data.map((point) => (
              <tr key={point.day}>
                <th scope="row">{point.day}</th>
                <td>{point.conversations}</td>
                <td>{point.resolved}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div aria-hidden="true" className="h-full w-full">
        <ResponsiveContainer width="100%" height="100%" debounce={80}>
          <AreaChart data={data} margin={{ left: 0, right: 14, top: 14, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 4" vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="day"
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
              dy={10}
            />
            <YAxis
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--muted-foreground)", fontSize: 11 }}
              width={45}
            />
            <Tooltip
              contentStyle={{
                background: "var(--card)",
                borderColor: "var(--border)",
                borderRadius: 8,
                fontSize: 12,
              }}
            />
            <Area
              isAnimationActive={false}
              type="monotone"
              dataKey="conversations"
              stroke="var(--primary)"
              fill="var(--primary-soft)"
              strokeWidth={2.4}
            />
            <Area
              isAnimationActive={false}
              type="monotone"
              dataKey="resolved"
              stroke="var(--muted-foreground)"
              fill="var(--muted)"
              strokeWidth={2.4}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </>
  );
});
