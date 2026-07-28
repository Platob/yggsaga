import type {
  AuditExecution,
  AuditIndex,
  AuditOrder,
  AuditPage,
  DatasetManifest,
  InstrumentBook,
  RecordIndexEntry,
  RecordPage,
  TradeDataset,
} from "@/lib/types";

function refreshableUrl(path: string, revision: number) {
  const separator = path.includes("?") ? "&" : "?";
  return `${path}${separator}revision=${revision}`;
}

export async function fetchDiskJson<T>(
  path: string,
  revision: number,
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(refreshableUrl(path, revision), {
    cache: "no-store",
    signal,
  });
  if (!response.ok) {
    throw new Error(`Disk dataset request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export function fetchManifest(
  revision: number,
  signal?: AbortSignal,
) {
  return fetchDiskJson<DatasetManifest>(
    "/data/manifest.json",
    revision,
    signal,
  );
}

export function fetchRecordIndex(
  manifest: DatasetManifest,
  revision: number,
  signal?: AbortSignal,
) {
  return fetchDiskJson<RecordIndexEntry[]>(
    manifest.recordIndexUrl,
    revision,
    signal,
  );
}

export function fetchRecordPage(
  manifest: DatasetManifest,
  page: number,
  revision: number,
  signal?: AbortSignal,
) {
  const pageCode = page.toString().padStart(4, "0");
  return fetchDiskJson<RecordPage>(
    manifest.recordPageUrlTemplate.replace("{page}", pageCode),
    revision,
    signal,
  );
}

export function fetchInstrumentBook(
  manifest: DatasetManifest,
  instrument: string,
  revision: number,
  signal?: AbortSignal,
) {
  return fetchDiskJson<InstrumentBook>(
    manifest.bookUrlTemplate.replace(
      "{instrument}",
      encodeURIComponent(instrument),
    ),
    revision,
    signal,
  );
}

export function fetchAuditIndex(
  manifest: DatasetManifest,
  revision: number,
  signal?: AbortSignal,
) {
  return fetchDiskJson<AuditIndex>(
    manifest.auditIndexUrl,
    revision,
    signal,
  );
}

export function fetchAuditOrderPage(
  manifest: DatasetManifest,
  page: number,
  revision: number,
  signal?: AbortSignal,
) {
  const pageCode = page.toString().padStart(4, "0");
  return fetchDiskJson<AuditPage<AuditOrder>>(
    manifest.auditOrderPageUrlTemplate.replace("{page}", pageCode),
    revision,
    signal,
  );
}

export function fetchAuditExecutionPage(
  manifest: DatasetManifest,
  page: number,
  revision: number,
  signal?: AbortSignal,
) {
  const pageCode = page.toString().padStart(4, "0");
  return fetchDiskJson<AuditPage<AuditExecution>>(
    manifest.auditExecutionPageUrlTemplate.replace(
      "{page}",
      pageCode,
    ),
    revision,
    signal,
  );
}

export function fetchTrades(
  manifest: DatasetManifest,
  revision: number,
  signal?: AbortSignal,
) {
  return fetchDiskJson<TradeDataset>(
    manifest.tradeUrl,
    revision,
    signal,
  );
}
