import { useEffect, useRef, useState } from "react";
import { Activity, AlertCircle, Layers, Search, Sparkles } from "lucide-react";
import Dashboard from "./Dashboard";
import { ApiError, fetchMacro, fetchStock } from "./api";
import type { MacroItem, Stock } from "./types";

const QUICK_TICKERS = ["TCS.NS", "RELIANCE.NS", "HDFCBANK.NS", "INFY.NS"];

const scrollToSection = (id: string) =>
  document
    .getElementById(id)
    ?.scrollIntoView({ behavior: "smooth", block: "start" });

export default function App() {
  const [stock, setStock] = useState<Stock | null>(null);
  const [macro, setMacro] = useState<MacroItem[]>([]);
  const [searchInput, setSearchInput] = useState(QUICK_TICKERS[0]);
  const [searchFeedback, setSearchFeedback] = useState<string | null>(null);
  const [isUpdating, setIsUpdating] = useState(false);

  const latestRequest = useRef(0);
  const selectedTicker = stock?.ticker;

  async function selectStock(input: string, shouldScroll = false) {
    const raw = input.trim().toUpperCase();
    if (!raw) return;
    const ticker = raw.endsWith(".NS") ? raw : `${raw}.NS`;

    const requestId = ++latestRequest.current;
    setIsUpdating(true);
    setSearchFeedback(null);
    try {
      const data = await fetchStock(ticker);
      if (requestId !== latestRequest.current) return; // a newer search replaced this one
      setStock(data);
      setSearchInput(data.ticker);
      if (shouldScroll) setTimeout(() => scrollToSection("about"), 100);
    } catch (err) {
      if (requestId !== latestRequest.current) return;
      setSearchFeedback(
        err instanceof ApiError
          ? err.message
          : "Something went wrong. Please try again.",
      );
    } finally {
      if (requestId === latestRequest.current) setIsUpdating(false);
    }
  }

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    selectStock(searchInput, true);
  };

  useEffect(() => {
    selectStock(QUICK_TICKERS[0]);
    fetchMacro()
      .then(setMacro)
      .catch(() => setMacro([]));
  }, []);

  return (
    <div className="min-h-screen bg-[#08101C] text-slate-100 antialiased selection:bg-[#38BDF8]/30 selection:text-white">
      {/* Subtle futuristic radial backdrop glow */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 left-1/2 h-[420px] w-[720px] -translate-x-1/2 rounded-full bg-[#38BDF8]/[0.06] blur-[120px]" />
        <div className="absolute bottom-0 right-0 h-[360px] w-[520px] rounded-full bg-[#10B981]/[0.04] blur-[120px]" />
      </div>

      <header className="sticky top-0 z-50 border-b border-[#1A3C5E]/80 bg-[#08101C]/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6 lg:px-8">
          {/* Brand */}
          <button
            type="button"
            onClick={() => scrollToSection("search")}
            className="flex items-center gap-2.5 text-left focus:outline-none"
          >
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-[#38BDF8]/40 bg-[#0D1B2A] shadow-[0_0_16px_rgba(56,189,248,0.2)]">
              <Activity className="h-5 w-5 text-[#38BDF8]" />
            </div>
            <div>
              <span className="block text-base font-bold tracking-tight text-white sm:text-lg">
                Finance Research
              </span>
              <span className="hidden text-[11px] font-medium tracking-wider text-slate-400 uppercase sm:block">
                Indian Equity Terminal
              </span>
            </div>
          </button>

          {/* Quick Section Jump Links */}
          <nav className="hidden items-center gap-1 md:flex">
            {[
              { label: "Search", id: "search" },
              { label: "About", id: "about" },
              { label: "Chart", id: "chart" },
              { label: "Market & News", id: "market-news" },
            ].map((item) => (
              <button
                key={item.label}
                type="button"
                onClick={() => scrollToSection(item.id)}
                className="rounded-lg px-3.5 py-2 text-sm font-medium text-slate-300 transition-colors hover:bg-[#112236] hover:text-[#38BDF8]"
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="relative z-10 mx-auto max-w-7xl space-y-10 px-4 py-8 sm:px-6 lg:px-8">
        {/* ==================================================================
            SECTION 1 — HERO: MACRO INFO SIDEBAR + TICKER SEARCH
        ================================================================== */}
        <section
          id="search"
          className="scroll-mt-24 grid grid-cols-1 gap-6 lg:grid-cols-12"
        >
          {/* LEFT SIDEBAR: MACRO INFO */}
          <aside className="rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/90 p-5 shadow-xl backdrop-blur-md lg:col-span-4 xl:col-span-3">
            <div className="mb-4 flex items-center justify-between border-b border-[#1A3C5E]/80 pb-3">
              <div className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-[#38BDF8]" />
                <h2 className="text-xs font-bold tracking-widest text-slate-200 uppercase">
                  MACRO INFO
                </h2>
              </div>
              <span className="font-mono text-[11px] text-slate-400">
                INDIA · IST
              </span>
            </div>

            <div className="space-y-3">
              {macro.length === 0 && (
                <p className="text-xs text-slate-400">
                  Market data unavailable.
                </p>
              )}
              {macro.map((item) => {
                const pillStyle =
                  item.status === "positive"
                    ? "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/30"
                    : item.status === "negative"
                      ? "bg-[#F43F5E]/15 text-[#F43F5E] border-[#F43F5E]/30"
                      : "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/30";

                return (
                  <div
                    key={item.label}
                    className="group flex items-center justify-between rounded-xl border border-[#1A3C5E]/60 bg-[#112236]/60 px-3.5 py-2.5 transition-colors hover:border-[#38BDF8]/40"
                  >
                    <div>
                      <p className="text-xs font-semibold text-slate-200">
                        {item.label}
                      </p>
                      <p className="text-[11px] text-slate-400">{item.sub}</p>
                    </div>
                    <div className="text-right">
                      <p className="font-mono text-sm font-bold text-white">
                        {item.value}
                      </p>
                      <span
                        className={`mt-0.5 inline-block rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${pillStyle}`}
                      >
                        {item.change}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </aside>

          {/* RIGHT / CENTER MAIN AREA: PROMINENT TICKER SEARCH */}
          <div className="relative flex flex-col justify-center overflow-hidden rounded-2xl border border-[#1A3C5E] bg-gradient-to-br from-[#0D1B2A] via-[#112236]/80 to-[#0D1B2A] p-6 shadow-2xl sm:p-10 lg:col-span-8 xl:col-span-9">
            {/* Subtle decorative grid accent */}
            <div
              className="pointer-events-none absolute inset-0 opacity-[0.07]"
              style={{
                backgroundImage:
                  "linear-gradient(to right, #38BDF8 1px, transparent 1px), linear-gradient(to bottom, #38BDF8 1px, transparent 1px)",
                backgroundSize: "36px 36px",
              }}
            />

            <div className="relative z-10 mx-auto w-full max-w-2xl text-center">
              <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-[#38BDF8]/30 bg-[#38BDF8]/10 px-3.5 py-1 text-xs font-medium text-[#38BDF8]">
                <Sparkles className="h-3.5 w-3.5" />
                <span>NSE XBRL + yfinance + FinBERT Sentiment Engine</span>
              </div>

              <h1 className="text-3xl font-extrabold tracking-tight text-white sm:text-4xl lg:text-5xl">
                Institutional Equity{" "}
                <span className="bg-gradient-to-r from-[#38BDF8] to-[#10B981] bg-clip-text text-transparent">
                  Intelligence
                </span>
              </h1>
              <p className="mx-auto mt-3 max-w-xl text-sm text-slate-400 sm:text-base">
                Analyze NSE-listed companies with verified XBRL balance sheets,
                technical momentum indicators, and AI-scored financial news.
              </p>

              {/* Search Bar + Glowing Search Button */}
              <form
                onSubmit={handleSearchSubmit}
                className="mt-8 flex flex-col gap-3 sm:flex-row"
              >
                <div className="relative flex-1">
                  <Search className="pointer-events-none absolute top-1/2 left-4 h-5 w-5 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={searchInput}
                    onChange={(e) => setSearchInput(e.target.value)}
                    placeholder="Enter NSE Ticker (e.g., TCS.NS, RELIANCE.NS)"
                    aria-label="Ticker Name"
                    className="w-full rounded-xl border border-[#1A3C5E] bg-[#08101C]/90 py-4 pr-4 pl-12 font-mono text-sm text-white placeholder-slate-500 shadow-inner transition-all focus:border-[#38BDF8] focus:ring-2 focus:ring-[#38BDF8]/30 focus:outline-none sm:text-base"
                  />
                </div>
                <button
                  type="submit"
                  disabled={isUpdating}
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#38BDF8] px-7 py-4 text-sm font-bold tracking-wider text-[#08101C] uppercase shadow-[0_0_25px_rgba(56,189,248,0.4)] transition-all hover:bg-[#5ccbfa] hover:shadow-[0_0_32px_rgba(56,189,248,0.6)] active:scale-[0.98]"
                >
                  <Search className="h-4 w-4" />
                  <span>SEARCH</span>
                </button>
              </form>

              {/* Inline feedback if unknown ticker */}
              {searchFeedback && (
                <div className="mt-3 flex items-center justify-center gap-2 rounded-lg border border-[#F59E0B]/40 bg-[#F59E0B]/10 px-3.5 py-2 text-xs text-[#F59E0B]">
                  <AlertCircle className="h-4 w-4 shrink-0" />
                  <span>{searchFeedback}</span>
                </div>
              )}

              {/* Quick-Select Ticker Pills */}
              <div className="mt-6 flex flex-wrap items-center justify-center gap-2.5">
                <span className="text-xs font-medium text-slate-400">
                  Quick Load:
                </span>
                {QUICK_TICKERS.map((tk) => {
                  const isActive = selectedTicker === tk;
                  return (
                    <button
                      key={tk}
                      type="button"
                      onClick={() => selectStock(tk, true)}
                      className={`rounded-full border px-3.5 py-1.5 font-mono text-xs font-semibold transition-all ${
                        isActive
                          ? "border-[#38BDF8] bg-[#38BDF8]/20 text-[#38BDF8] shadow-[0_0_12px_rgba(56,189,248,0.25)]"
                          : "border-[#1A3C5E] bg-[#08101C]/70 text-slate-300 hover:border-[#38BDF8]/50 hover:text-white"
                      }`}
                    >
                      {tk}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </section>

        {!stock && isUpdating && (
          <div className="rounded-2xl border border-[#1A3C5E] bg-[#0D1B2A]/95 p-8 text-center text-sm text-slate-300">
            Analysing… the first request can take a minute (market data +
            FinBERT model load).
          </div>
        )}

        {stock && <Dashboard stock={stock} isUpdating={isUpdating} />}
      </main>
    </div>
  );
}
