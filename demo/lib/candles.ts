import type { BookSnapshot } from "@/lib/types";

export type BookCandle = {
  open: number;
  high: number;
  low: number;
  close: number;
  startUnix: string;
  endUnix: string;
  startIndex: number;
  endIndex: number;
  observations: number;
};

export function buildBookCandles(
  timeline: BookSnapshot[],
  maximumCandles = 72,
): BookCandle[] {
  if (!Number.isInteger(maximumCandles) || maximumCandles <= 0) {
    throw new RangeError("maximumCandles must be a positive integer");
  }
  const priced = timeline.flatMap((snapshot, index) => {
    if (snapshot.midPx === null) return [];
    return [{
      index,
      price: snapshot.midPx,
      unix: snapshot.unix,
      unixMs: Number(BigInt(snapshot.unix) / 1_000_000n),
    }];
  });
  if (!priced.length) return [];

  const firstUnixMs = priced[0].unixMs;
  const lastUnixMs = priced.at(-1)!.unixMs;
  const bucketMs = Math.max(
    1,
    Math.ceil((lastUnixMs - firstUnixMs + 1) / maximumCandles),
  );
  const candles = new Map<number, BookCandle>();
  for (const observation of priced) {
    const bucket = Math.floor(
      (observation.unixMs - firstUnixMs) / bucketMs,
    );
    const candle = candles.get(bucket);
    if (!candle) {
      candles.set(bucket, {
        open: observation.price,
        high: observation.price,
        low: observation.price,
        close: observation.price,
        startUnix: observation.unix,
        endUnix: observation.unix,
        startIndex: observation.index,
        endIndex: observation.index,
        observations: 1,
      });
      continue;
    }
    candle.high = Math.max(candle.high, observation.price);
    candle.low = Math.min(candle.low, observation.price);
    candle.close = observation.price;
    candle.endUnix = observation.unix;
    candle.endIndex = observation.index;
    candle.observations += 1;
  }
  return [...candles.values()];
}
