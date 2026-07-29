import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatCompact(value: number) {
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

export function formatBytes(value: number) {
  if (value < 1_000) return `${value} B`;
  if (value < 1_000_000) return `${(value / 1_000).toFixed(1)} KB`;
  return `${(value / 1_000_000).toFixed(2)} MB`;
}

export function formatPrice(value: number | null | undefined) {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: 6,
  }).format(value);
}

const quoteCurrencies = [
  "USD",
  "EUR",
  "GBP",
  "JPY",
  "CHF",
  "CAD",
  "AUD",
  "NZD",
  "CNY",
  "HKD",
  "SGD",
  "BTC",
  "ETH",
];

export function instrumentQuoteCurrency(
  instrument: string | null | undefined,
) {
  const compact = (instrument ?? "")
    .toUpperCase()
    .replace(/[^A-Z]/g, "");
  return (
    quoteCurrencies.find(
      (currency) =>
        compact.length > currency.length &&
        compact.endsWith(currency),
    ) ?? null
  );
}

export function instrumentQuantityUnit(
  instrument: string | null | undefined,
  priceCurrency?: string | null,
) {
  const compact = (instrument ?? "")
    .toUpperCase()
    .replace(/[^A-Z]/g, "");
  if (compact.length === 6) {
    const quote = instrumentQuoteCurrency(compact);
    if (quote && compact.endsWith(quote)) {
      return compact.slice(0, compact.length - quote.length);
    }
  }
  return compact && priceCurrency ? "SHARE" : null;
}

function utcDate(value: string | number): Date | null {
  try {
    const date =
      typeof value === "string" && /^-?\d+$/.test(value)
        ? new Date(Number(BigInt(value) / 1_000_000n))
        : new Date(value);
    return Number.isNaN(date.getTime()) ? null : date;
  } catch {
    return null;
  }
}

export function formatUtcDateTime(
  value: string | number | null | undefined,
) {
  if (value === null || value === undefined || value === "") return "—";
  const date = utcDate(value);
  if (!date) return "—";
  return `${date.toISOString().slice(0, 23).replace("T", " ")} UTC`;
}

export function formatUtcTime(
  value: string | number | null | undefined,
) {
  if (value === null || value === undefined || value === "") return "—";
  const date = utcDate(value);
  if (!date) return "—";
  return `${date.toISOString().slice(11, 23)} UTC`;
}

export function formatUtcDate(
  value: string | number | null | undefined,
) {
  if (value === null || value === undefined || value === "") return "—";
  const date = utcDate(value);
  if (!date) return "—";
  return date.toISOString().slice(0, 10);
}
