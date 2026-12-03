import { useState } from "react";
import { coffeeApi, createIdempotencyKey } from "../api/client";
import type { BroadcastDraft, BroadcastRecord } from "../api/types";
import { useResource } from "../hooks/useResource";
import { Button, ErrorState, Field, Loader, Panel } from "./ui";

const empty: BroadcastDraft = {
  title: "",
  message: "",
  audience: { mode: "without_phone", user_ids: [] },
};

export function TelegramBroadcastEditor() {
  const records = useResource(coffeeApi.getBroadcasts);
  const [form, setForm] = useState(empty);
  const [record, setRecord] = useState<BroadcastRecord | null>(null);
  const [count, setCount] = useState<number | null>(null);
  const [result, setResult] = useState("");
  const [key, setKey] = useState(createIdempotencyKey);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const change = (next: BroadcastDraft) => {
    setForm(next);
    setCount(null);
    setRecord(null);
    setKey(createIdempotencyKey());
  };
  const action = async (execute: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await execute();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason
          : new Error("Не удалось выполнить действие"),
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel>
      <h2>Рассылки в Telegram</h2>
      {records.loading && <Loader />}
      {records.error && (
        <ErrorState error={records.error} onRetry={records.reload} compact />
      )}
      {records.data?.items.map((item) =>
        item.status === "draft" ? (
          <Button
            key={item.id}
            variant="ghost"
            disabled={busy}
            onClick={() => {
              change({
                title: item.title,
                message: item.message,
                audience: item.audience,
              });
              setRecord(item);
            }}
          >
            {item.title}
          </Button>
        ) : (
          <p key={item.id}>
            {item.title} · Доставлено {item.success_count}, ошибки{" "}
            {item.failure_count}, пропущено {item.skipped_count}
          </p>
        ),
      )}
      <div className="form">
        <Field label="Название черновика">
          <input
            value={form.title}
            maxLength={200}
            disabled={busy}
            onChange={(event) => change({ ...form, title: event.target.value })}
          />
        </Field>
        <Field label="Текст рассылки">
          <textarea
            value={form.message}
            maxLength={1024}
            disabled={busy}
            onChange={(event) =>
              change({ ...form, message: event.target.value })
            }
          />
        </Field>
        <Field label="Аудитория">
          <select
            value={form.audience.mode}
            disabled={busy}
            onChange={(event) =>
              change({
                ...form,
                audience: {
                  mode: event.target
                    .value as BroadcastDraft["audience"]["mode"],
                  user_ids: [],
                },
              })
            }
          >
            <option value="without_phone">Без подтверждённого телефона</option>
            <option value="all_active">Все активные гости</option>
            <option value="selected">Выбранные клиенты</option>
          </select>
        </Field>
        {form.audience.mode === "selected" && (
          <Field label="UUID клиентов">
            <textarea
              value={form.audience.user_ids.join(" ")}
              disabled={busy}
              onChange={(event) =>
                change({
                  ...form,
                  audience: {
                    mode: "selected",
                    user_ids: event.target.value.split(/[\s,;]+/),
                  },
                })
              }
            />
          </Field>
        )}
        <Button
          disabled={busy || !form.title.trim() || !form.message.trim()}
          onClick={() =>
            void action(async () => {
              setCount(
                (
                  await coffeeApi.previewBroadcast({
                    ...form,
                    audience: {
                      ...form.audience,
                      user_ids: form.audience.user_ids.filter(Boolean),
                    },
                  })
                ).audience_count,
              );
            })
          }
        >
          Предпросмотр рассылки
        </Button>
        {count !== null && (
          <>
            <p>Получателей по текущему фильтру: {count}</p>
            <p style={{ whiteSpace: "pre-wrap" }}>{form.message}</p>
            <Button
              disabled={busy || Boolean(record)}
              onClick={() =>
                void action(async () => {
                  setRecord(
                    await coffeeApi.createBroadcastDraft(
                      {
                        ...form,
                        audience: {
                          ...form.audience,
                          user_ids: form.audience.user_ids.filter(Boolean),
                        },
                      },
                      key,
                    ),
                  );
                  await records.reload();
                })
              }
            >
              Сохранить черновик
            </Button>
            {record && (
              <Button
                disabled={busy || !count}
                onClick={() => {
                  if (
                    !window.confirm(
                      `Подтвердить отправку рассылки? Получателей по предпросмотру: ${count}.`,
                    )
                  )
                    return;
                  void action(async () => {
                    const confirmed = await coffeeApi.confirmBroadcast(
                      record.id,
                    );
                    setResult(
                      `Рассылка поставлена в очередь, получателей: ${confirmed.recipient_count}.`,
                    );
                    setCount(null);
                    setRecord(null);
                    await records.reload();
                  });
                }}
              >
                Подтвердить отправку
              </Button>
            )}
          </>
        )}
        {result && <p role="status">{result}</p>}
        {error && <ErrorState error={error} compact />}
      </div>
    </Panel>
  );
}
