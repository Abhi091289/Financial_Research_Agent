import type { PricePoint } from "./types";

// Tailwind class strings for the coloured badges (written out in full so Tailwind can see them).
const GREEN = "border-[#10B981]/40 bg-[#10B981]/15 text-[#10B981]";
const AMBER = "border-[#F59E0B]/40 bg-[#F59E0B]/15 text-[#F59E0B]";
const RED = "border-[#F43F5E]/40 bg-[#F43F5E]/15 text-[#F43F5E]";

export const verdictStyle = (signal: string) =>
  signal.includes("BUY")
    ? `${GREEN} shadow-[0_0_20px_rgba(16,185,129,0.2)]`
    : signal.includes("SELL")
      ? `${RED} shadow-[0_0_20px_rgba(244,63,94,0.2)]`
      : `${AMBER} shadow-[0_0_20px_rgba(245,158,11,0.2)]`;

export const sentimentStyle = (overall: string) =>
  overall === "Bullish" ? GREEN : overall === "Bearish" ? RED : AMBER;

export const scoreTone = (score: number) =>
  score >= 75
    ? "bg-[#10B981]/15 text-[#10B981]"
    : score >= 50
      ? "bg-[#F59E0B]/15 text-[#F59E0B]"
      : "bg-[#F43F5E]/15 text-[#F43F5E]";

// Custom Recharts tooltip
export function StockChartTooltip({
  active,
  payload,
  label,
  show200DMA,
}: {
  active?: boolean;
  payload?: { payload: PricePoint }[];
  label?: string;
  show200DMA: boolean;
}) {
  if (!active || !payload || !payload.length) return null;
  const row = payload[0].payload;
  return (
    <div className="rounded-xl border border-[#1A3C5E] bg-[#08101C]/95 px-4 py-3 shadow-2xl backdrop-blur-md">
      <p className="mb-2 text-xs font-medium tracking-wide text-slate-400">
        {label}
      </p>
      <div className="space-y-1.5 font-mono text-xs">
        <div className="flex items-center justify-between gap-6">
          <span className="text-slate-300">Close Price</span>
          <span className="font-semibold text-[#38BDF8]">
            ₹{row.close.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
          </span>
        </div>
        {show200DMA && row.dma200 != null && (
          <div className="flex items-center justify-between gap-6">
            <span className="text-slate-300">200 DMA</span>
            <span className="font-semibold text-[#F59E0B]">
              ₹
              {row.dma200.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
            </span>
          </div>
        )}
        <div className="flex items-center justify-between gap-6 border-t border-[#1A3C5E]/70 pt-1.5">
          <span className="text-slate-400">Volume</span>
          <span className="text-slate-200">
            {(row.volume / 1e6).toFixed(2)}M
          </span>
        </div>
      </div>
    </div>
  );
}

// Circular fundamental-score ring
export function ScoreRing({ score }: { score: number }) {
  const radius = 32;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (score / 100) * circumference;
  const strokeColor =
    score >= 75 ? "#10B981" : score >= 50 ? "#F59E0B" : "#F43F5E";

  return (
    <div className="relative flex h-20 w-20 shrink-0 items-center justify-center">
      <svg className="h-20 w-20 -rotate-90" viewBox="0 0 80 80">
        <circle
          cx="40"
          cy="40"
          r={radius}
          fill="none"
          stroke="#1A3C5E"
          strokeWidth="6"
        />
        <circle
          cx="40"
          cy="40"
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth="6"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: "stroke-dashoffset 0.7s ease" }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="font-mono text-lg font-bold text-white">{score}</span>
        <span className="font-mono text-[10px] text-slate-400">/100</span>
      </div>
    </div>
  );
}
