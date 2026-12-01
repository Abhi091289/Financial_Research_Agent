// Shape of the JSON returned by the backend (research/dashboard.py).

export interface Row {
  label: string;
  value: string;
  highlight?: "positive" | "negative";
  source?: string;
}

export interface PricePoint {
  date: string;
  close: number;
  dma200: number | null;
  volume: number;
}

export interface NewsItem {
  title: string;
  source: string;
  link: string;
  date: string;
  sentiment: "POSITIVE" | "NEGATIVE" | "NEUTRAL";
  confidence: number; // percent
}

export interface Stock {
  ticker: string;
  nseSymbol: string;
  name: string;
  sector: string;
  industry: string;
  currentPrice: number;
  dayChange: number;
  dayChangePct: number;
  marketCapLakhCr: string;
  headquarters: string;
  ceo: string;
  employees: string;
  website: string;
  latestFinancialDate: string;
  summary: string;
  verdict: {
    signal: string; // STRONG BUY | BUY | HOLD | SELL | STRONG SELL | INSUFFICIENT DATA
    score: number;
    consensus: string;
    analysts: number;
    targetMean: number | null;
    targetRange: string;
    impliedPct: number | null;
  };
  fundamentalScore: {
    score: number;
    grade: string;
    roe: string;
    roce: string;
    pe: string;
    debtToEquity: string;
  };
  technicalSummary: {
    stance: string;
    rsi14: number;
    dma200Status: string;
    dma200Trend: string;
    macdSignal: string;
  };
  fundamentals: Row[];
  balanceSheet: Row[];
  balanceSheetSource: string;
  technicals: Row[];
  newsSentiment: {
    overall: string;
    avgScore: number;
    counts: { positive: number; neutral: number; negative: number };
  };
  news: NewsItem[];
  priceHistory: PricePoint[];
}

export interface MacroItem {
  label: string;
  value: string;
  change: string;
  status: "positive" | "negative" | "neutral";
  sub: string;
}
