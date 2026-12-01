/** "₹2,572.50", or "N/A" when the backend had no value. */
export const inr = (v: number | null | undefined) =>
  v == null
    ? "N/A"
    : `₹${v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** "+4.87%" / "-6.36%", or "N/A". */
export const signedPct = (v: number | null | undefined) =>
  v == null ? "N/A" : `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`;
