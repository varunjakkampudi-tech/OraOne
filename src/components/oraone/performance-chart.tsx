import { memo } from "react";

type TrendPoint = { day: string; conversations: number; resolved: number };

/**
 * Weekly conversations as grouped bars (mint = total, deep teal = answered).
 * Hand-drawn SVG with a fixed viewBox: bars and day labels can never clip or
 * overlap, at any width, and there is no chart-library measurement step.
 */
export default memo(function PerformanceChart({ data }: { data: TrendPoint[] }) {
  const totalConversations = data.reduce((sum, point) => sum + point.conversations, 0);
  const totalResolved = data.reduce((sum, point) => sum + point.resolved, 0);
  const peak = Math.max(...data.flatMap((d) => [d.conversations, d.resolved]), 1);
  const W = 720;
  const H = 235;
  const padTop = 14;
  const padBottom = 30;
  const plotH = H - padTop - padBottom;
  const slot = W / Math.max(data.length, 1);
  const barW = Math.min(30, slot * 0.3);
  const y = (value: number) => padTop + plotH - (value / peak) * plotH;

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
      <svg
        aria-hidden="true"
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto max-h-full w-full"
        role="presentation"
      >
        {[0.25, 0.5, 0.75, 1].map((f) => (
          <line
            key={f}
            x1={0}
            x2={W}
            y1={padTop + plotH * (1 - f)}
            y2={padTop + plotH * (1 - f)}
            stroke="var(--border)"
            strokeDasharray="3 4"
          />
        ))}
        {data.map((point, i) => {
          const cx = slot * i + slot / 2;
          return (
            <g key={point.day}>
              <rect
                x={cx - barW - 3}
                y={y(point.conversations)}
                width={barW}
                height={padTop + plotH - y(point.conversations)}
                rx={5}
                fill="#90d3c8"
              >
                <title>{`${point.day}: ${point.conversations} conversations`}</title>
              </rect>
              <rect
                x={cx + 3}
                y={y(point.resolved)}
                width={barW}
                height={padTop + plotH - y(point.resolved)}
                rx={5}
                fill="#0f5c54"
              >
                <title>{`${point.day}: ${point.resolved} answered by AI`}</title>
              </rect>
              <text
                x={cx}
                y={H - 8}
                textAnchor="middle"
                fontSize={12}
                fill="var(--muted-foreground)"
              >
                {point.day}
              </text>
            </g>
          );
        })}
      </svg>
    </>
  );
});
