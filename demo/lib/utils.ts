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
