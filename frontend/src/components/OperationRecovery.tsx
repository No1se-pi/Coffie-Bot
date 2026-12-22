import { useEffect, useState } from "react";
import { checkOperation } from "../api/client";
import {
  changed,
  readPending,
  releasePending,
  type Pending,
} from "../api/pending";

const labels: Record<string, string> = {
  pending: "Ожидает подтверждения",
  committed: "Выполнена",
  rejected: "Отклонена",
  reversed: "Отменена",
  cancelled: "Отменена",
  failed: "Не выполнена",
  completed: "Завершена",
  confirmed: "Подтверждена",
  draft: "Черновик",
};
export function OperationRecovery({ actor }: { actor: string }) {
  const [pending, setPending] = useState<Pending | null>(null);
  const [message, setMessage] = useState("");
  const [canDismiss, setCanDismiss] = useState(false);
  const [attempt, refresh] = useState(0);
  useEffect(() => {
    let live = true;
    const retry = () => refresh((n) => n + 1);
    async function check() {
      setCanDismiss(false);
      try {
        const p = readPending(actor);
        setPending(p);
        if (!p) return;
        setMessage("Проверяем результат…");
        const result = await checkOperation(p.key, p.kind, p.diagnostic);
        if (!live || readPending(actor)?.key !== p.key) return;
        if (result.operation_id) {
          setMessage(
            (labels[result.status] ?? "Запись найдена") +
              ". Номер операции " +
              result.operation_id,
          );
          setCanDismiss(true);
        } else {
          setMessage(
            "Результат пока неизвестен. Сверьте историю и проверьте ещё раз через минуту. Не повторяйте операцию.",
          );
          setCanDismiss(Date.now() - p.started >= 60000);
        }
      } catch {
        if (live)
          setMessage(
            "Не удалось проверить результат. Проверьте связь и историю операций.",
          );
      }
    }
    void check();
    window.addEventListener(changed, retry);
    window.addEventListener("online", retry);
    window.addEventListener("storage", retry);
    return () => {
      live = false;
      window.removeEventListener(changed, retry);
      window.removeEventListener("online", retry);
      window.removeEventListener("storage", retry);
    };
  }, [actor, attempt]);
  if (!pending) return null;
  return (
    <section
      className="panel"
      role="status"
      style={{ overflowWrap: "anywhere" }}
    >
      <strong>Предыдущая операция</strong>
      <p>{message}</p>
      <p>Код обращения: {pending.diagnostic}</p>
      <button type="button" onClick={() => refresh((n) => n + 1)}>
        Проверить результат
      </button>
      {canDismiss && (
        <button
          type="button"
          onClick={() => {
            releasePending(actor, pending.key);
            window.location.reload();
          }}
        >
          Я сверил результат с историей
        </button>
      )}
    </section>
  );
}
