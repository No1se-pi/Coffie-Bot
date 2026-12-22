import { useRef, useState } from "react";
import { ApiError, createIdempotencyKey } from "../api/client";

// Only the mounted form owns the payload. The API persists the opaque key. Never persist phone, QR or address data.
export function useFinancialIntent() {
  const intent = useRef<{
    body: string;
    key: string;
    busy: boolean;
    unknown: boolean;
  } | null>(null);
  const [checking, setChecking] = useState(false);
  async function run<T>(
    payload: object,
    send: (key: string) => Promise<T>,
  ): Promise<T> {
    const body = JSON.stringify(payload);
    const active = intent.current ?? {
      body,
      key: createIdempotencyKey(),
      busy: false,
      unknown: false,
    };
    if (active.busy || active.body !== body)
      throw new Error(
        "Сначала проверьте предыдущую операцию в истории. Данные изменились.",
      );
    active.busy = true;
    intent.current = active;
    try {
      for (let attempt = 0; ; attempt++) {
        try {
          const result = await send(active.key);
          intent.current = null;
          return result;
        } catch (reason) {
          if (
            !(reason instanceof ApiError) ||
            reason.status === 0 ||
            reason.status >= 500
          ) {
            active.unknown = true;
            if (attempt === 0 && reason instanceof ApiError) {
              setChecking(true);
              continue;
            }
            throw new Error(
              "Результат не подтверждён. Проверьте историю. Повтор с теми же данными сохранит код операции.",
            );
          }
          if (!active.unknown) intent.current = null;
          throw reason;
        }
      }
    } finally {
      active.busy = false;
      setChecking(false);
    }
  }
  return { run, checking };
}
export const checkingText =
  "Проверяем результат операции. Не проводите её повторно до завершения проверки.";
