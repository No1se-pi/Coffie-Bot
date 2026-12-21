import { renderHook, act } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { useFinancialIntent } from "../hooks/useFinancialIntent";
it("keeps a key through unknown outcomes and distinguishes another identical purchase", async () => {
  const { result } = renderHook(useFinancialIntent);
  const send = vi.fn(async (key: string) => key);
  const timeout = new ApiError("timeout", { status: 0 });
  send.mockRejectedValueOnce(timeout).mockRejectedValueOnce(timeout);
  await act(async () => {
    await expect(result.current.run({ amount: 1 }, send)).rejects.toThrow(
      "Результат не подтверждён",
    );
    await expect(result.current.run({ amount: 2 }, send)).rejects.toThrow(
      "Данные изменились",
    );
    await result.current.run({ amount: 1 }, send);
    await result.current.run({ amount: 1 }, send);
  });
  expect(send).toHaveBeenCalledTimes(4);
  expect(new Set(send.mock.calls.slice(0, 3).map(([k]) => k)).size).toBe(1);
  expect(send.mock.calls[2]).not.toEqual(send.mock.calls[3]);
});
