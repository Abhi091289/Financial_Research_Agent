import { useMemo, useState } from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  Building2,
  Clock,
  Cpu,
  ExternalLink,
  FileText,
  Globe,
  MapPin,
  Newspaper,
  ShieldCheck,
  TrendingUp,
  Users,
} from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { inr, signedPct } from "./format";
import type { Stock } from "./types";
import {
  ScoreRing,
  StockChartTooltip,
  scoreTone,
  sentimentStyle,
  verdictStyle,
} from "./Widgets";

// Number of trading days shown for each timeframe button.
const TIMEFRAME_DAYS: Record<string, number> = {
  "1M": 21,
  "3M": 63,
  "6M": 126,
  "1Y": 252,
  "3Y": 756,
};

export default function Dashboard({
  stock,
  isUpdating,
}: {
  stock: Stock;
  isUpdating: boolean;
}) {
  const [timeframe, setTimeframe] = useState("1Y");
  const [show200DMA, setShow200DMA] = useState(true);
  const [activeMarketTab, setActiveMarketTab] = useState("fundamentals");

  const chartData = useMemo(
    () => stock.priceHistory.slice(-TIMEFRAME_DAYS[timeframe]),
    [stock, timeframe],
  );
  const verdictBadgeStyle = verdictStyle(stock.verdict.signal);
  const overallSentimentColor = sentimentStyle(stock.newsSentiment.overall);

  return (
    <div
      className={`space-y-10 transition-opacity duration-300 ${isUpdating ? "opacity-40" : "opacity-100"}`}
    >
      {/* ================================================================
              SECTION 2 — ABOUT COMPANY (FULL-WIDTH CARD)
          ================================================================ */}
      <section
        id="about"
        className="scroll-mt-24 rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-6 shadow-xl backdrop-blur-md sm:p-8"
      >
        <div className="mb-5 flex items-center gap-2 border-b border-[#1A3C5E]/80 pb-3">
          <Building2 className="h-4 w-4 text-[#38BDF8]" />
          <h2 className="text-xs font-bold tracking-widest text-[#38BDF8] uppercase">
            About Company
          </h2>
        </div>

        {/* Header Row: Name, Badges, Price & Market Cap */}
        <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h3 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">
                {stock.name}
              </h3>
              <span className="rounded-md border border-[#38BDF8]/40 bg-[#38BDF8]/15 px-2.5 py-0.5 font-mono text-xs font-bold text-[#38BDF8]">
                NSE: {stock.nseSymbol}
              </span>
            </div>
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              <span className="rounded-lg border border-[#1A3C5E] bg-[#112236] px-2.5 py-1 text-xs font-medium text-slate-300">
                Sector: <strong className="text-white">{stock.sector}</strong>
              </span>
              <span className="rounded-lg border border-[#1A3C5E] bg-[#112236] px-2.5 py-1 text-xs font-medium text-slate-300">
                Industry:{" "}
                <strong className="text-white">{stock.industry}</strong>
              </span>
            </div>
          </div>

          {/* Price & Market Cap */}
          <div className="flex flex-wrap items-end gap-6 rounded-xl border border-[#1A3C5E]/80 bg-[#112236]/70 px-5 py-3.5">
            <div>
              <p className="text-[11px] font-medium tracking-wider text-slate-400 uppercase">
                Current Price
              </p>
              <div className="mt-0.5 flex items-baseline gap-2.5">
                <span className="font-mono text-2xl font-extrabold text-white sm:text-3xl">
                  ₹
                  {stock.currentPrice.toLocaleString("en-IN", {
                    minimumFractionDigits: 2,
                  })}
                </span>
                <span
                  className={`inline-flex items-center gap-0.5 rounded-md border px-2 py-0.5 font-mono text-xs font-semibold ${
                    stock.dayChange >= 0
                      ? "border-[#10B981]/35 bg-[#10B981]/15 text-[#10B981]"
                      : "border-[#F43F5E]/35 bg-[#F43F5E]/15 text-[#F43F5E]"
                  }`}
                >
                  {stock.dayChange >= 0 ? (
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  ) : (
                    <ArrowDownRight className="h-3.5 w-3.5" />
                  )}
                  {stock.dayChange >= 0 ? "+" : ""}
                  {stock.dayChange.toFixed(2)} (
                  {stock.dayChangePct >= 0 ? "+" : ""}
                  {stock.dayChangePct.toFixed(2)}%)
                </span>
              </div>
            </div>

            <div className="border-l border-[#1A3C5E] pl-5">
              <p className="text-[11px] font-medium tracking-wider text-slate-400 uppercase">
                Market Cap
              </p>
              <p className="mt-1 font-mono text-lg font-bold text-[#38BDF8]">
                {stock.marketCapLakhCr}
              </p>
            </div>
          </div>
        </div>

        {/* Metadata Strip */}
        <div className="mt-6 grid grid-cols-2 gap-3 rounded-xl border border-[#1A3C5E]/70 bg-[#08101C]/60 p-4 sm:grid-cols-3 lg:grid-cols-5">
          {[
            { icon: MapPin, label: "Headquarters", value: stock.headquarters },
            { icon: ShieldCheck, label: "CEO / MD", value: stock.ceo },
            {
              icon: Users,
              label: "Employees",
              value: stock.employees,
              mono: true,
            },
            { icon: Globe, label: "Website", value: stock.website },
            {
              icon: FileText,
              label: "Latest Financial Stmt",
              value: stock.latestFinancialDate,
              mono: true,
            },
          ].map((meta) => {
            const Icon = meta.icon;
            return (
              <div key={meta.label} className="space-y-1">
                <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                  <Icon className="h-3.5 w-3.5 text-[#38BDF8]" />
                  <span>{meta.label}</span>
                </div>
                <p
                  className={`text-sm font-semibold text-slate-100 ${
                    meta.mono ? "font-mono" : ""
                  }`}
                >
                  {meta.value}
                </p>
              </div>
            );
          })}
        </div>

        {/* Business Summary */}
        <p className="mt-5 text-sm leading-relaxed text-slate-300 sm:text-[15px]">
          {stock.summary}
        </p>
      </section>

      {/* ================================================================
              SECTION 3 — VERDICT SCORES + STOCK PRICE CHART
          ================================================================ */}
      <section id="chart" className="scroll-mt-24 space-y-6">
        {/* TOP ROW: 3 EQUAL-WIDTH CARDS */}
        <div className="grid grid-cols-1 gap-5 md:grid-cols-3">
          {/* 1. BUY / SELL CARD */}
          <div className="flex flex-col justify-between rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold tracking-widest text-slate-400 uppercase">
                BUY / SELL
              </span>
              <span className="font-mono text-xs text-slate-400">
                Score {stock.verdict.score}/100 · {stock.verdict.analysts}{" "}
                analysts
              </span>
            </div>

            <div className="my-4 flex items-center justify-between">
              <span
                className={`rounded-xl border px-4 py-2 font-mono ${stock.verdict.signal.length > 8 ? "text-base" : "text-2xl"} font-extrabold tracking-wider ${verdictBadgeStyle}`}
              >
                {stock.verdict.signal}
              </span>
              <div className="text-right">
                <p className="text-xs text-slate-400">Consensus</p>
                <p className="font-mono text-sm font-bold text-white">
                  {stock.verdict.consensus}
                </p>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 rounded-xl border border-[#1A3C5E]/70 bg-[#112236]/60 p-3 font-mono text-xs">
              <div>
                <span className="block font-sans text-[11px] text-slate-400">
                  Mean Target
                </span>
                <span className="font-bold text-white">
                  {inr(stock.verdict.targetMean)}
                </span>
              </div>
              <div className="text-right">
                <span className="block font-sans text-[11px] text-slate-400">
                  Implied Move
                </span>
                <span
                  className={`font-bold ${
                    (stock.verdict.impliedPct ?? 0) >= 0
                      ? "text-[#10B981]"
                      : "text-[#F43F5E]"
                  }`}
                >
                  {signedPct(stock.verdict.impliedPct)}
                </span>
              </div>
            </div>
          </div>

          {/* 2. FUNDAMENTAL SCORE CARD */}
          <div className="flex flex-col justify-between rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold tracking-widest text-slate-400 uppercase">
                FUNDAMENTAL SCORE
              </span>
              <span
                className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${scoreTone(stock.fundamentalScore.score)}`}
              >
                {" "}
                {stock.fundamentalScore.grade}
              </span>
            </div>

            <div className="my-3 flex items-center gap-4">
              <ScoreRing score={stock.fundamentalScore.score} />
              <div className="grid flex-1 grid-cols-2 gap-x-3 gap-y-2 font-mono text-xs">
                <div>
                  <span className="block font-sans text-[10px] text-slate-400">
                    ROE (TTM)
                  </span>
                  <span className="font-semibold text-[#10B981]">
                    {stock.fundamentalScore.roe}
                  </span>
                </div>
                <div>
                  <span className="block font-sans text-[10px] text-slate-400">
                    ROCE (TTM)
                  </span>
                  <span className="font-semibold text-[#10B981]">
                    {stock.fundamentalScore.roce}
                  </span>
                </div>
                <div>
                  <span className="block font-sans text-[10px] text-slate-400">
                    Trailing P/E
                  </span>
                  <span className="font-semibold text-white">
                    {stock.fundamentalScore.pe}
                  </span>
                </div>
                <div>
                  <span className="block font-sans text-[10px] text-slate-400">
                    Debt / Equity
                  </span>
                  <span className="font-semibold text-[#38BDF8]">
                    {stock.fundamentalScore.debtToEquity}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* 3. TECHNICAL CARD */}
          <div className="flex flex-col justify-between rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <span className="text-xs font-bold tracking-widest text-slate-400 uppercase">
                TECHNICAL
              </span>
              <Cpu className="h-4 w-4 text-[#38BDF8]" />
            </div>

            <div className="my-3 flex items-center justify-between">
              <span className="text-xl font-bold text-white">
                {stock.technicalSummary.stance}
              </span>
              <span className="rounded-lg border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-2.5 py-1 font-mono text-xs font-semibold text-[#38BDF8]">
                RSI {stock.technicalSummary.rsi14}
              </span>
            </div>

            <div className="space-y-1.5 rounded-xl border border-[#1A3C5E]/70 bg-[#112236]/60 p-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">200DMA Status</span>
                <span
                  className={`font-mono font-semibold ${stock.technicalSummary.dma200Status.startsWith("Above") ? "text-[#10B981]" : "text-[#F43F5E]"}`}
                >
                  {" "}
                  {stock.technicalSummary.dma200Status} ·{" "}
                  {stock.technicalSummary.dma200Trend}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">MACD Signal</span>
                <span className="font-medium text-slate-100">
                  {stock.technicalSummary.macdSignal}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* BOTTOM FULL-WIDTH CARD: STOCK PRICE CHART */}
        <div className="rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-5 shadow-xl sm:p-6">
          <div className="mb-5 flex flex-col justify-between gap-4 border-b border-[#1A3C5E]/80 pb-4 sm:flex-row sm:items-center">
            <div className="flex items-center gap-2.5">
              <BarChart3 className="h-5 w-5 text-[#38BDF8]" />
              <div>
                <h2 className="text-sm font-bold tracking-widest text-white uppercase">
                  STOCK PRICE CHART
                </h2>
                <p className="font-mono text-xs text-slate-400">
                  {stock.ticker} · Closing Price (INR) & 200-Day Moving Average
                </p>
              </div>
            </div>

            {/* Controls: 200DMA Toggle + Timeframe Buttons */}
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => setShow200DMA((prev) => !prev)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 font-mono text-xs font-semibold transition-all ${
                  show200DMA
                    ? "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#F59E0B]"
                    : "border-[#1A3C5E] bg-[#112236] text-slate-400 hover:text-slate-200"
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    show200DMA ? "bg-[#F59E0B]" : "bg-slate-500"
                  }`}
                />
                200DMA
              </button>

              <div className="flex items-center rounded-lg border border-[#1A3C5E] bg-[#08101C] p-1">
                {Object.keys(TIMEFRAME_DAYS).map((tf) => (
                  <button
                    key={tf}
                    type="button"
                    onClick={() => setTimeframe(tf)}
                    className={`rounded-md px-2.5 py-1 font-mono text-xs font-semibold transition-all ${
                      timeframe === tf
                        ? "bg-[#38BDF8] text-[#08101C] shadow"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {tf}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Interactive Chart */}
          <div className="h-[340px] w-full sm:h-[380px]">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart
                data={chartData}
                margin={{ top: 10, right: 12, left: 0, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="priceFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#38BDF8" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#38BDF8" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  stroke="#1A3C5E"
                  strokeDasharray="3 3"
                  strokeOpacity={0.45}
                  vertical={false}
                />
                <XAxis
                  dataKey="date"
                  stroke="#64748B"
                  tick={{
                    fill: "#94A3B8",
                    fontSize: 11,
                    fontFamily: "monospace",
                  }}
                  tickLine={false}
                  axisLine={{ stroke: "#1A3C5E" }}
                  minTickGap={32}
                />
                <YAxis
                  domain={["auto", "auto"]}
                  stroke="#64748B"
                  tick={{
                    fill: "#94A3B8",
                    fontSize: 11,
                    fontFamily: "monospace",
                  }}
                  tickLine={false}
                  axisLine={false}
                  tickFormatter={(val) => `₹${val.toLocaleString("en-IN")}`}
                  width={74}
                />
                <Tooltip
                  content={<StockChartTooltip show200DMA={show200DMA} />}
                  cursor={{
                    stroke: "#38BDF8",
                    strokeDasharray: "4 4",
                    strokeOpacity: 0.6,
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="close"
                  stroke="#38BDF8"
                  strokeWidth={2.5}
                  fill="url(#priceFill)"
                  activeDot={{
                    r: 5,
                    fill: "#38BDF8",
                    stroke: "#08101C",
                    strokeWidth: 2,
                  }}
                />
                {show200DMA && (
                  <Line
                    type="monotone"
                    dataKey="dma200"
                    stroke="#F59E0B"
                    strokeWidth={1.8}
                    strokeDasharray="5 4"
                    dot={false}
                    activeDot={{ r: 4, fill: "#F59E0B" }}
                  />
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* ================================================================
              SECTION 4 — MARKET DATA & NEWS DATA (50/50 TWO-COLUMN SPLIT)
          ================================================================ */}
      <section
        id="market-news"
        className="scroll-mt-24 grid grid-cols-1 gap-6 lg:grid-cols-2"
      >
        {/* LEFT COLUMN: MARKET DATA (TABBED PANEL) */}
        <div className="flex flex-col rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-5 shadow-xl sm:p-6">
          <div className="mb-4 flex flex-col justify-between gap-3 border-b border-[#1A3C5E]/80 pb-4 sm:flex-row sm:items-center">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-5 w-5 text-[#38BDF8]" />
              <h2 className="text-sm font-bold tracking-widest text-white uppercase">
                Market DATA
              </h2>
            </div>

            {/* 3 Tabs */}
            <div className="flex flex-wrap gap-1 rounded-xl border border-[#1A3C5E] bg-[#08101C] p-1">
              {[
                { id: "fundamentals", label: "Fundamentals" },
                { id: "balanceSheet", label: "Balance Sheet" },
                { id: "technicals", label: "Technicals" },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveMarketTab(tab.id)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                    activeMarketTab === tab.id
                      ? "bg-[#38BDF8] text-[#08101C] shadow"
                      : "text-slate-400 hover:text-white"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          {/* Tab Content */}
          <div className="flex-1 divide-y divide-[#1A3C5E]/50">
            {activeMarketTab === "fundamentals" &&
              stock.fundamentals.map((row) => (
                <div
                  key={row.label}
                  className="flex items-center justify-between py-2.5 text-sm transition-colors hover:bg-[#112236]/40"
                >
                  <span className="text-slate-300">{row.label}</span>
                  <span
                    className={`font-mono font-semibold ${
                      row.highlight === "positive"
                        ? "text-[#10B981]"
                        : row.highlight === "negative"
                          ? "text-[#F43F5E]"
                          : "text-white"
                    }`}
                  >
                    {row.value}
                  </span>
                </div>
              ))}

            {activeMarketTab === "balanceSheet" && (
              <>
                <div className="mb-2 flex items-center justify-between rounded-lg border border-[#38BDF8]/25 bg-[#38BDF8]/10 px-3 py-2 text-xs text-[#38BDF8]">
                  <span>Source: {stock.balanceSheetSource}</span>
                  <span className="font-mono">Units: ₹ Cr</span>
                </div>
                {stock.balanceSheet.map((row) => (
                  <div
                    key={row.label}
                    className="flex items-center justify-between py-3 text-sm transition-colors hover:bg-[#112236]/40"
                  >
                    <div>
                      <span className="text-slate-200">{row.label}</span>
                      <span className="ml-2 rounded bg-[#112236] px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                        {row.source}
                      </span>
                    </div>
                    <span className="font-mono font-bold text-white">
                      {row.value}
                    </span>
                  </div>
                ))}
              </>
            )}

            {activeMarketTab === "technicals" &&
              stock.technicals.map((row) => (
                <div
                  key={row.label}
                  className="flex items-center justify-between py-2.5 text-sm transition-colors hover:bg-[#112236]/40"
                >
                  <span className="text-slate-300">{row.label}</span>
                  <span
                    className={`font-mono font-semibold ${
                      row.highlight === "positive"
                        ? "text-[#10B981]"
                        : row.highlight === "negative"
                          ? "text-[#F43F5E]"
                          : "text-white"
                    }`}
                  >
                    {row.value}
                  </span>
                </div>
              ))}
          </div>
        </div>

        {/* RIGHT COLUMN: NEWS DATA (FINBERT SENTIMENT) */}
        <div className="flex flex-col rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-5 shadow-xl sm:p-6">
          <div className="mb-4 flex items-center justify-between border-b border-[#1A3C5E]/80 pb-4">
            <div className="flex items-center gap-2">
              <Newspaper className="h-5 w-5 text-[#38BDF8]" />
              <h2 className="text-sm font-bold tracking-widest text-white uppercase">
                NEWS DATA
              </h2>
            </div>
            <span className="rounded-md border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-[#38BDF8]">
              ProsusAI/finbert
            </span>
          </div>

          {/* FinBERT Sentiment Summary Bar */}
          <div
            className={`mb-4 grid grid-cols-1 gap-3 rounded-xl border border-[#1A3C5E]/80 bg-[#112236]/75 p-4 sm:grid-cols-3 ${stock.news.length ? "" : "hidden"}`}
          >
            <div>
              <span className="block text-[11px] text-slate-400">
                Overall Sentiment
              </span>
              <span
                className={`mt-1 inline-block rounded-md border px-2.5 py-0.5 text-xs font-bold ${overallSentimentColor}`}
              >
                {stock.newsSentiment.overall}
              </span>
            </div>
            <div>
              <span className="block text-[11px] text-slate-400">
                Avg Score (-1 to +1)
              </span>
              <span className="mt-1 block font-mono text-base font-bold text-white">
                {stock.newsSentiment.avgScore >= 0 ? "+" : ""}
                {stock.newsSentiment.avgScore.toFixed(2)}
              </span>
            </div>
            <div>
              <span className="block text-[11px] text-slate-400">
                Article Breakdown
              </span>
              <div className="mt-1 flex items-center gap-2 font-mono text-xs font-semibold">
                <span className="text-[#10B981]">
                  +{stock.newsSentiment.counts.positive}
                </span>
                <span className="text-slate-500">/</span>
                <span className="text-[#F59E0B]">
                  {stock.newsSentiment.counts.neutral}
                </span>
                <span className="text-slate-500">/</span>
                <span className="text-[#F43F5E]">
                  -{stock.newsSentiment.counts.negative}
                </span>
              </div>
            </div>
          </div>

          {stock.news.length === 0 && (
            <p className="rounded-xl border border-[#F59E0B]/30 bg-[#F59E0B]/10 px-4 py-3 text-xs text-[#F59E0B]">
              News sentiment is unavailable (FinBERT not installed, or Google
              News could not be reached).
            </p>
          )}
          {/* Scrollable News Feed */}
          <div className="max-h-[430px] space-y-3 overflow-y-auto pr-1">
            {stock.news.map((article, idx) => {
              const pill =
                article.sentiment === "POSITIVE"
                  ? "border-[#10B981]/40 bg-[#10B981]/15 text-[#10B981]"
                  : article.sentiment === "NEGATIVE"
                    ? "border-[#F43F5E]/40 bg-[#F43F5E]/15 text-[#F43F5E]"
                    : "border-[#F59E0B]/40 bg-[#F59E0B]/15 text-[#F59E0B]";

              return (
                <a
                  key={idx}
                  href={article.link}
                  target="_blank"
                  rel="noreferrer"
                  className="group block rounded-xl border border-[#1A3C5E]/70 bg-[#112236]/50 p-4 transition-all hover:border-[#38BDF8]/50 hover:bg-[#112236]/90"
                >
                  <div className="flex items-start justify-between gap-3">
                    <h3 className="text-sm leading-snug font-medium text-slate-100 group-hover:text-[#38BDF8]">
                      {article.title}
                    </h3>
                    <ExternalLink className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500 transition-colors group-hover:text-[#38BDF8]" />
                  </div>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-xs text-slate-400">
                      <span className="font-semibold text-slate-300">
                        {article.source}
                      </span>
                      <span>·</span>
                      <span className="inline-flex items-center gap-1 font-mono text-[11px]">
                        <Clock className="h-3 w-3" />
                        {article.date}
                      </span>
                    </div>
                    <span
                      className={`rounded-md border px-2 py-0.5 font-mono text-[10px] font-bold ${pill}`}
                    >
                      {article.sentiment} {article.confidence}%
                    </span>
                  </div>
                </a>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}
