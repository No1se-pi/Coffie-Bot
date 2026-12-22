import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OperationRecovery } from "../components/OperationRecovery";
import { readPending, releasePending, savePending } from "../api/pending";
import {
  code,
  diagnosticState,
  displayed,
  observe,
  parsed,
  renderingResult,
  renderFailure,
  installDiagnostics,
} from "../diagnostics";

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("recovers only the original actor's command without submitting it again", async () => {
  const p = {
    kind: "purchase_accrual",
    key: crypto.randomUUID(),
    diagnostic: code(),
    started: Date.now(),
  };
  savePending("first", p);
  const fetcher = vi
    .fn()
    .mockResolvedValue(
      new Response(
        JSON.stringify({ operation_id: "found-123", status: "committed" }),
        { status: 200 },
      ),
    );
  vi.stubGlobal("fetch", fetcher);
  const other = render(<OperationRecovery actor="other" />);
  expect(fetcher).not.toHaveBeenCalled();
  other.unmount();
  render(<OperationRecovery actor="first" />);
  await waitFor(() => expect(screen.getByText(/found-123/)).toBeTruthy());
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher.mock.calls[0]?.[0]).toMatch(/\/me\/operation-result$/);
  expect(JSON.parse(fetcher.mock.calls[0]?.[1].body)).toEqual({
    kind: p.kind,
    key: p.key,
  });
  act(() => releasePending("first", crypto.randomUUID()));
  expect(readPending("first")).toEqual(p);
});
it("keeps client observations while offline and distinguishes failed and successful renders", async () => {
  vi.useFakeTimers();
  const online = vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  const fetcher = vi.fn().mockResolvedValue({ status: 204 });
  vi.stubGlobal("fetch", fetcher);
  installDiagnostics(() => "lab");
  const id = code(),
    value = {};
  observe("balance", "click", id);
  observe("balance", "network", id);
  parsed(value, id);
  renderingResult(value);
  renderFailure();
  expect(diagnosticState.lastCode).toBe(id);
  const ok = code(),
    another = {};
  parsed(another, ok);
  renderingResult(another);
  displayed("balance", another);
  await vi.advanceTimersByTimeAsync(2000);
  expect(fetcher).not.toHaveBeenCalled();
  online.mockReturnValue(true);
  window.dispatchEvent(new Event("online"));
  await vi.advanceTimersByTimeAsync(2000);
  const events = JSON.parse(fetcher.mock.calls[0]?.[1].body).events as {
    code: string;
    stage: string;
  }[];
  expect(events.filter((e) => e.code === id).map((e) => e.stage)).toEqual([
    "click",
    "network",
    "react",
  ]);
  expect(events.some((e) => e.code === ok && e.stage === "rendered")).toBe(
    true,
  );
  online.mockRestore();
});
