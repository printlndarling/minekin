import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import type { KinReadAdapter, ReadFailure, ReadResult } from "../domain/adapter";
import type { MemoryInfo } from "../domain/model";
import { POLL_INTERVAL_MS } from "./useKinReads";

/**
 * The read that backs the 记忆 page. It is a pure GET — `gateway/memory_read.py` hands out no
 * token and has no write partner, so there is no mutation and no CSRF capture here; memory is
 * written only by the judging sites in Core. The read is on the same cadence as the other
 * panels, and the shell's data-page row and the memory page share one query key rather than
 * opening two polls for the same document.
 */
export interface MemoryRead {
  readonly memory: MemoryInfo | null;
  readonly failure: ReadFailure | null;
  readonly isLoading: boolean;
  readonly isFetching: boolean;
  readonly sourceRef: string | null;
}

export function useMemoryRead(adapter: KinReadAdapter): MemoryRead {
  const descriptor = adapter.describe();
  const query = useQuery({
    queryKey: ["memory", descriptor.id],
    queryFn: ({ signal }) => adapter.memory(signal) as Promise<ReadResult<MemoryInfo>>,
    refetchInterval: POLL_INTERVAL_MS,
    refetchOnWindowFocus: false,
  });

  return useMemo<MemoryRead>(() => {
    const data = query.data;
    return {
      memory: data !== undefined && data.ok ? data.value : null,
      failure: data !== undefined && !data.ok ? data.failure : null,
      isLoading: query.isLoading,
      isFetching: query.isFetching,
      sourceRef: data !== undefined && data.ok ? data.sourceRef : null,
    };
  }, [query.data, query.isLoading, query.isFetching]);
}
