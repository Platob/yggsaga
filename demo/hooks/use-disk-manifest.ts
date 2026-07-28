"use client";

import { useEffect, useState } from "react";
import { fetchManifest } from "@/lib/disk-data";
import type { DatasetManifest } from "@/lib/types";

export function useDiskManifest(revision: number) {
  const [manifest, setManifest] = useState<DatasetManifest | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchManifest(revision, controller.signal)
      .then(setManifest)
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(
          reason instanceof Error
            ? reason.message
            : "Unable to read the disk dataset",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [revision]);

  return { manifest, loading, error };
}
