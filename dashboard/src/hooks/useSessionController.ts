import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import type { KinReadAdapter, ReadFailure, ReadResult } from "../domain/adapter";
import type { PauseRequest, PauseResult, ResumeRequest, SessionControlInfo, StopRequest, StopResult } from "../domain/model";
import { POLL_INTERVAL_MS } from "./useKinReads";

/**
 * The authorized control writes on the Dashboard session surface: a confirmed stop of the Kin's
 * recorded clients, and a confirmed pause or resume of the autonomous job this Gateway started.
 * `gateway/session_control.py` answers the read with the observed state, the verbs the composed
 * surface can carry out, and the managed job's pause object. A verb the job does not report stays
 * a named `unavailableControls` reason, and this hook never pretends otherwise.
 *
 * The read is on the same 5 s cadence as the read-only panels. A write is only submitted after the
 * session read handed out the CSRF token, and `stopAllowed` mirrors the exact predicate the server
 * enforces, so the button enables for the same reason Core would act rather than a poll that raced
 * a launch. A `202` from pause or resume means the job accepted the request, not that the boundary
 * was reached; the polled read carries the state that actually applied.
 */

/** The settled result of a stop attempt: either Core's report, or the refusal. */
export interface StopOutcome {
  readonly ok: boolean;
  readonly result: StopResult | null;
  readonly failure: ReadFailure | null;
}

/** The settled result of a pause or resume request: the job's state, or the refusal. */
export interface PauseOutcome {
  readonly ok: boolean;
  readonly result: PauseResult | null;
  readonly failure: ReadFailure | null;
}

export interface SessionRead {
  readonly session: SessionControlInfo | null;
  readonly failure: ReadFailure | null;
  readonly isLoading: boolean;
  readonly isFetching: boolean;
  readonly sourceRef: string | null;
}

/**
 * The read alone, so the shell's data-page row and the session page share one query key instead of
 * opening two polls for the same answer.
 */
export function useSessionRead(adapter: KinReadAdapter): SessionRead {
  const descriptor = adapter.describe();
  const query = useQuery({
    queryKey: ["session", descriptor.id],
    queryFn: ({ signal }) => adapter.session(signal) as Promise<ReadResult<SessionControlInfo>>,
    refetchInterval: POLL_INTERVAL_MS,
    refetchOnWindowFocus: false,
  });

  return useMemo<SessionRead>(() => {
    const data = query.data;
    return {
      session: data !== undefined && data.ok ? data.value : null,
      failure: data !== undefined && !data.ok ? data.failure : null,
      isLoading: query.isLoading,
      isFetching: query.isFetching,
      sourceRef: data !== undefined && data.ok ? data.sourceRef : null,
    };
  }, [query.data, query.isLoading, query.isFetching]);
}

export interface SessionController extends SessionRead {
  readonly pending: boolean;
  readonly outcome: StopOutcome | null;
  readonly pausePending: boolean;
  readonly resumePending: boolean;
  readonly controlOutcome: PauseOutcome | null;
  submit(request: StopRequest): void;
  clearOutcome(): void;
  pause(): void;
  resume(): void;
  clearControlOutcome(): void;
}

function controlOutcome(settled: ReadResult<PauseResult> | undefined): PauseOutcome | null {
  if (settled === undefined) return null;
  return settled.ok
    ? { ok: true, result: settled.value, failure: null }
    : { ok: false, result: null, failure: settled.failure };
}

export function useSessionController(adapter: KinReadAdapter): SessionController {
  const descriptor = adapter.describe();
  const queryClient = useQueryClient();
  const read = useSessionRead(adapter);

  const mutation = useMutation({
    mutationFn: (request: StopRequest) => adapter.stopSession(request),
    // A server refusal (idle Kin, missing confirm, skipped CSRF read) is an answer the write
    // surface gave on purpose, not an exception, so it resolves here too and the panel renders the
    // named reason. Only an accepted stop changes the session — refetch so the panel shows the state
    // Core landed in rather than what the read happened to show before the button was pressed.
    onSuccess: (result: ReadResult<StopResult>) => {
      if (result.ok) void queryClient.invalidateQueries({ queryKey: ["session", descriptor.id] });
    },
  });

  // A pause and a resume share one published outcome: they are two answers to one question, and a
  // stale pause receipt left beside a fresh resume reply would read as two pending controls.
  const pauseMutation = useMutation({
    mutationFn: (request: PauseRequest) => adapter.pauseSession(request),
    onSuccess: (result: ReadResult<PauseResult>) => {
      if (result.ok) void queryClient.invalidateQueries({ queryKey: ["session", descriptor.id] });
    },
  });
  const resumeMutation = useMutation({
    mutationFn: (request: ResumeRequest) => adapter.resumeSession(request),
    onSuccess: (result: ReadResult<PauseResult>) => {
      if (result.ok) void queryClient.invalidateQueries({ queryKey: ["session", descriptor.id] });
    },
  });

  return useMemo<SessionController>(() => {
    const settled = mutation.data;
    const pauseSettled = pauseMutation.data;
    const resumeSettled = resumeMutation.data;
    return {
      ...read,
      pending: mutation.isPending,
      outcome:
        settled === undefined
          ? null
          : settled.ok
            ? { ok: true, result: settled.value, failure: null }
            : { ok: false, result: null, failure: settled.failure },
      pausePending: pauseMutation.isPending,
      resumePending: resumeMutation.isPending,
      controlOutcome: controlOutcome(resumeSettled ?? pauseSettled),
      submit: (request: StopRequest) => mutation.mutate(request),
      clearOutcome: () => mutation.reset(),
      pause: () => {
        resumeMutation.reset();
        pauseMutation.mutate({ confirm: true });
      },
      resume: () => {
        pauseMutation.reset();
        resumeMutation.mutate({ confirm: true });
      },
      clearControlOutcome: () => {
        pauseMutation.reset();
        resumeMutation.reset();
      },
    };
    // `mutation.mutate`/`reset` are stable references TanStack keeps across renders; naming the
    // fields actually read keeps the memo honest without re-binding on every poll.
  }, [
    read,
    mutation.data,
    mutation.isPending,
    mutation.mutate,
    mutation.reset,
    pauseMutation.data,
    pauseMutation.isPending,
    pauseMutation.mutate,
    pauseMutation.reset,
    resumeMutation.data,
    resumeMutation.isPending,
    resumeMutation.mutate,
    resumeMutation.reset,
    descriptor.id,
    queryClient,
  ]);
}
