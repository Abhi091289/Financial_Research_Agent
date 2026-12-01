import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import fixture from "./test/stock.json";
import type { Stock } from "./types";

const stock = fixture as unknown as Stock;
const MACRO = [
  {
    label: "NIFTY 50",
    value: "25,000.00",
    change: "+0.50%",
    status: "positive",
    sub: "NSE Benchmark",
  },
];

function mockApi(analyze: (url: string) => Response) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url.startsWith("/api/macro") ? Response.json(MACRO) : analyze(url),
    ),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("dashboard", () => {
  it("renders the backend payload", async () => {
    mockApi(() => Response.json(stock));
    render(<App />);
    expect(await screen.findByText("Test Company Limited")).toBeTruthy();
    expect(screen.getByText(stock.verdict.signal)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Balance Sheet" }));
    expect(screen.getByText(/Source: yfinance/)).toBeTruthy();
    expect(
      screen.getByText("Good news").closest("a")?.getAttribute("href"),
    ).toBe("https://example.com/a");
    expect(await screen.findByText("NIFTY 50")).toBeTruthy();
  });

  it("requests the .NS ticker typed by the user", async () => {
    mockApi(() => Response.json(stock));
    render(<App />);
    await screen.findByText("Test Company Limited");
    fireEvent.change(screen.getByLabelText("Ticker Name"), {
      target: { value: "infy" },
    });
    fireEvent.submit(screen.getByLabelText("Ticker Name").closest("form")!);
    await waitFor(() =>
      expect(
        (fetch as ReturnType<typeof vi.fn>).mock.calls.some(
          ([u]) => u === "/api/analyze/INFY.NS",
        ),
      ).toBe(true),
    );
  });

  it("shows the backend error message", async () => {
    mockApi(() =>
      Response.json(
        { detail: "No price data found for NSE symbol NOPE" },
        { status: 404 },
      ),
    );
    render(<App />);
    expect(await screen.findByText(/No price data found/)).toBeTruthy();
  });

  it("reports when the backend is unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Promise.reject(new TypeError("network"))),
    );
    render(<App />);
    expect(await screen.findByText(/Cannot reach the backend/)).toBeTruthy();
  });

  it("copes with missing analyst targets and no news", async () => {
    const sparse: Stock = {
      ...stock,
      verdict: {
        ...stock.verdict,
        targetMean: null,
        impliedPct: null,
        signal: "INSUFFICIENT DATA",
      },
      news: [],
      newsSentiment: {
        overall: "Unavailable",
        avgScore: 0,
        counts: { positive: 0, neutral: 0, negative: 0 },
      },
    };
    mockApi(() => Response.json(sparse));
    render(<App />);
    expect(await screen.findByText("INSUFFICIENT DATA")).toBeTruthy();
    expect(screen.getAllByText("N/A").length).toBeGreaterThan(0);
    expect(screen.getByText(/News sentiment is unavailable/)).toBeTruthy();
  });

  it("keeps the latest search when an older response arrives late", async () => {
    const beta = { ...stock, ticker: "BETA.NS", name: "Beta Limited" } as Stock;
    let releaseSlow: (r: Response) => void = () => {};
    const slow = new Promise<Response>((resolve) => (releaseSlow = resolve));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.startsWith("/api/macro")) return Response.json(MACRO);
        if (url === "/api/analyze/TCS.NS") return Response.json(stock);
        if (url === "/api/analyze/SLOW.NS") return slow;
        return Response.json(beta);
      }),
    );
    render(<App />);
    await screen.findByText("Test Company Limited");

    const input = screen.getByLabelText("Ticker Name");
    const form = input.closest("form")!;
    fireEvent.change(input, { target: { value: "slow" } });
    fireEvent.submit(form);
    fireEvent.change(input, { target: { value: "beta" } });
    fireEvent.submit(form);
    await screen.findByText("Beta Limited");

    releaseSlow(Response.json({ ...stock, name: "Slow Limited" }));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText("Slow Limited")).toBeNull();
    expect(screen.getByText("Beta Limited")).toBeTruthy();
  });

  it("has no status pill or footer text", async () => {
    mockApi(() => Response.json(stock));
    render(<App />);
    await screen.findByText("Test Company Limited");
    expect(screen.queryByText(/FastAPI Ready/)).toBeNull();
    expect(screen.queryByText(/Ready for FastAPI Integration/)).toBeNull();
    expect(screen.queryByText(/Indian Equity Analytics Terminal/)).toBeNull();
    expect(document.querySelector("footer")).toBeNull();
  });
});
