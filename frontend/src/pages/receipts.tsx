import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { coffeeApi, createIdempotencyKey } from "../api/client";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Field,
  Loader,
  Page,
  Panel,
} from "../components/ui";
import { useResource } from "../hooks/useResource";
import { formatDateTime, formatMoney } from "../utils/format";

const riskLabels: Record<string, string> = {
  high_amount: "Необычно высокая сумма",
  staff_hour_volume: "Много чеков у сотрудника за час",
  repeated_amount: "Часто повторяется одинаковая сумма",
  customer_day_volume: "Много чеков у одного клиента",
  duplicate_receipt_number: "Повторяется номер чека",
  missing_photo: "Нет обязательной фотографии",
  frequent_staff_cancellations: "Частые отмены чеков сотрудником",
};

export function ReceiptQuickForm({
  userId,
  venueId,
  locationId,
}: {
  userId: string;
  venueId: string | null;
  locationId?: string;
}) {
  const [amount, setAmount] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [uploaded, setUploaded] = useState<{ file: File; id: string } | null>(
    null,
  );
  const [key, setKey] = useState(createIdempotencyKey);
  const [accrue, setAccrue] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const [createdDraft, setCreatedDraft] = useState(false);
  const [submittedForAccrual, setSubmittedForAccrual] = useState(false);
  const rotate = () => setKey(createIdempotencyKey());
  const submit = async (event: FormEvent, draft = false) => {
    event.preventDefault();
    if (busy) return;
    const amountMinor = Math.round(Number(amount.replace(",", ".")) * 100);
    if (
      !venueId ||
      (!draft && !file) ||
      !Number.isSafeInteger(amountMinor) ||
      amountMinor <= 0
    ) {
      setError(
        new Error(
          draft
            ? "Выберите точку и укажите сумму чека"
            : "Выберите точку, укажите сумму и фотографию чека",
        ),
      );
      return;
    }
    setBusy(true);
    setError(null);
    try {
      let mediaId: string | null = null;
      if (file && !draft) {
        mediaId =
          uploaded?.file === file
            ? uploaded.id
            : (await coffeeApi.uploadReceiptMedia(file)).id;
        setUploaded({ file, id: mediaId });
      }
      const receipt = await coffeeApi.createReceipt(
        {
          user_id: userId,
          venue_id: venueId,
          accrual_location_id: draft || accrue ? locationId : undefined,
          amount_minor: amountMinor,
          image_media_id: mediaId,
          save_as_draft: draft || undefined,
          receipt_number: null,
          external_id: null,
          fiscal_data: {},
          note: null,
          source: "manual",
        },
        key,
      );
      setCreatedId(receipt.id);
      setCreatedDraft(draft);
      setSubmittedForAccrual(Boolean(receipt.loyalty_operation_id));
      setAmount("");
      setFile(null);
      setUploaded(null);
      rotate();
    } catch (reason) {
      setError(
        reason instanceof Error
          ? reason
          : new Error("Не удалось сохранить чек"),
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel>
      <h2>Ручной чек</h2>
      <p className="muted">Быстрый сценарий: сумма, фотография и сохранение.</p>
      <form className="form" onSubmit={(event) => void submit(event)}>
        <Field label="Сумма, ₽">
          <input
            value={amount}
            disabled={busy}
            onChange={(event) => {
              setAmount(event.target.value);
              rotate();
            }}
            inputMode="decimal"
            placeholder="450"
            required
          />
        </Field>
        <Field label="Фотография чека">
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            disabled={busy}
            onChange={(event) => {
              setFile(event.target.files?.[0] ?? null);
              rotate();
            }}
            required
            key={createdId ?? "new-receipt"}
          />
        </Field>
        {locationId && (
          <label className="checkbox">
            <input
              type="checkbox"
              checked={accrue}
              disabled={busy}
              onChange={(event) => {
                setAccrue(event.target.checked);
                rotate();
              }}
            />
            Начислить баллы за эту покупку
          </label>
        )}
        <Button type="submit" disabled={busy || !venueId}>
          {busy ? "Сохраняем…" : "Сохранить чек"}
        </Button>
        {!file && (
          <Button
            type="button"
            variant="secondary"
            disabled={busy || !venueId || !amount}
            onClick={(event) => void submit(event, true)}
          >
            Сохранить черновик без фото
          </Button>
        )}
      </form>
      {createdId && (
        <p className="notice">
          {createdDraft ? (
            <Link to={`/staff/receipts/${createdId}`}>
              Открыть черновик чека
            </Link>
          ) : (
            <>Чек {createdId.slice(0, 8)} сохранён.</>
          )}
          {submittedForAccrual && " Операция лояльности записана в истории."}
        </p>
      )}
      {error && <ErrorState error={error} compact />}
    </Panel>
  );
}

export function ReceiptsPage() {
  const [filters, setFilters] = useState({
    staff: "",
    venue: "",
    day: "",
    state: "",
  });
  const [offset, setOffset] = useState(0);
  const resource = useResource(
    () =>
      coffeeApi.getReceipts(
        Object.fromEntries(
          Object.entries({ ...filters, offset: String(offset) }).filter(
            ([, v]) => v,
          ),
        ),
      ),
    [filters, offset],
  );
  return (
    <Page title="Ручные чеки" eyebrow="История и сигналы проверки">
      <Panel>
        <form
          className="card-list"
          onSubmit={(e) => {
            e.preventDefault();
            const data = new FormData(e.currentTarget);
            setOffset(0);
            setFilters({
              staff: String(data.get("staff")),
              venue: String(data.get("venue")),
              day: String(data.get("day")),
              state: String(data.get("state")),
            });
          }}
          onReset={() => {
            setOffset(0);
            setFilters({ staff: "", venue: "", day: "", state: "" });
          }}
        >
          <label>
            Сотрудник
            <input
              name="staff"
              maxLength={150}
              placeholder="Имя или часть имени"
            />
          </label>
          <label>
            Заведение
            <input name="venue" maxLength={150} placeholder="Название" />
          </label>
          <label>
            Рабочий день
            <input type="date" name="day" />
          </label>
          <label>
            Статус чека
            <select name="state">
              <option value="">Все</option>
              <option value="active">Активен</option>
              <option value="draft">Черновик</option>
              <option value="cancelled">Отменён</option>
            </select>
          </label>
          <div className="action-row">
            <Button type="submit">Применить</Button>
            <Button type="reset">Сбросить</Button>
          </div>
        </form>
      </Panel>
      {offset > 0 && (
        <Button onClick={() => setOffset(offset - 25)}>Предыдущие чеки</Button>
      )}
      {resource.loading && <Loader />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {!resource.loading &&
        !resource.error &&
        resource.data &&
        (resource.data.items.length ? (
          <div className="card-list">
            {resource.data.items.slice(0, 25).map((receipt) => (
              <Panel key={receipt.id} className="order-card">
                <div className="row-between">
                  <strong>{receipt.customer_name}</strong>
                  <Badge
                    tone={receipt.status === "active" ? "success" : "danger"}
                  >
                    {receipt.status === "cancelled"
                      ? "Отменён"
                      : receipt.is_draft
                        ? "Черновик"
                        : "Активен"}
                  </Badge>
                </div>
                <p>
                  {receipt.venue_name} · {formatMoney(receipt.amount_minor)}
                </p>
                <small>
                  {receipt.staff_name} · {formatDateTime(receipt.created_at)}
                </small>
                {receipt.risk_flags.length > 0 && (
                  <Badge tone="warning">
                    Сигналов: {receipt.risk_flags.length}
                  </Badge>
                )}
                <Link
                  className="button button--secondary"
                  to={`/staff/receipts/${receipt.id}`}
                >
                  Открыть
                </Link>
              </Panel>
            ))}
          </div>
        ) : (
          <EmptyState
            title="Чеков пока нет"
            text="Проверьте фильтры или выберите другой день."
          />
        ))}
      {!resource.loading &&
        !resource.error &&
        (resource.data?.items.length ?? 0) > 25 && (
          <Button onClick={() => setOffset(offset + 25)}>Следующие чеки</Button>
        )}
    </Page>
  );
}

export function ReceiptDetailPage() {
  const { receiptId = "" } = useParams();
  const resource = useResource(
    () => coffeeApi.getReceipt(receiptId),
    [receiptId],
  );
  const [number, setNumber] = useState("");
  const [externalId, setExternalId] = useState("");
  const [note, setNote] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [accrueOnCompletion, setAccrueOnCompletion] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<Error | null>(null);
  const [photo, setPhoto] = useState<{ id: string; url: string } | null>(null);
  const [loadingPhoto, setLoadingPhoto] = useState(false);
  useEffect(() => {
    return () => {
      if (photo) URL.revokeObjectURL(photo.url);
    };
  }, [photo]);
  const showPhoto = async (id: string) => {
    setLoadingPhoto(true);
    setActionError(null);
    try {
      setPhoto({
        id,
        url: URL.createObjectURL(await coffeeApi.getReceiptPhoto(id)),
      });
    } catch (reason) {
      setActionError(
        reason instanceof Error ? reason : new Error("Не удалось открыть фото"),
      );
    } finally {
      setLoadingPhoto(false);
    }
  };
  useEffect(() => {
    if (!resource.data) return;
    setNumber(resource.data.receipt_number ?? "");
    setExternalId(resource.data.external_id ?? "");
    setNote(resource.data.note ?? "");
  }, [resource.data]);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!resource.data || busy) return;
    setBusy(true);
    setActionError(null);
    try {
      const mediaId = file
        ? (await coffeeApi.uploadReceiptMedia(file)).id
        : resource.data.image_media_id;
      await coffeeApi.editReceipt(receiptId, {
        image_media_id: mediaId,
        accrue_on_completion: accrueOnCompletion || undefined,
        receipt_number: number.trim() || null,
        external_id: externalId.trim() || null,
        fiscal_data: resource.data.fiscal_data,
        note: note.trim() || null,
      });
      setFile(null);
      setAccrueOnCompletion(false);
      await resource.reload();
    } catch (reason) {
      setActionError(
        reason instanceof Error
          ? reason
          : new Error("Не удалось сохранить чек"),
      );
    } finally {
      setBusy(false);
    }
  };
  const cancel = async () => {
    if (busy || !window.confirm("Отменить чек?")) return;
    setBusy(true);
    setActionError(null);
    try {
      await coffeeApi.cancelReceipt(receiptId);
      await resource.reload();
    } catch (reason) {
      setActionError(
        reason instanceof Error ? reason : new Error("Не удалось отменить чек"),
      );
    } finally {
      setBusy(false);
    }
  };
  const receipt = resource.data;
  return (
    <Page
      title="Карточка чека"
      eyebrow={
        receipt
          ? `${receipt.customer_name} · ${formatMoney(receipt.amount_minor)}`
          : undefined
      }
    >
      {resource.loading && <Loader />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {receipt && (
        <div className="stack">
          {actionError && <ErrorState error={actionError} compact />}
          {receipt.risk_flags.length > 0 && (
            <Panel>
              <h2>Сигналы проверки</h2>
              {receipt.risk_flags.map((flag) => (
                <p key={flag.code}>{riskLabels[flag.code] ?? flag.code}</p>
              ))}
            </Panel>
          )}
          <Panel>
            <h2>Метаданные</h2>
            {receipt.image_media_id &&
              (photo && photo.id === receipt.image_media_id ? (
                <img
                  src={photo.url}
                  alt="Фотография чека"
                  onError={() => {
                    setPhoto(null);
                    setActionError(
                      new Error(
                        "Не удалось показать чек. Загрузите фото ещё раз.",
                      ),
                    );
                  }}
                  style={{ maxWidth: "100%" }}
                />
              ) : (
                <Button
                  disabled={loadingPhoto}
                  onClick={() => void showPhoto(receipt.image_media_id!)}
                >
                  Показать фото
                </Button>
              ))}
            <form className="form" onSubmit={(event) => void save(event)}>
              <Field label="Номер чека" hint="Можно добавить позже">
                <input
                  value={number}
                  onChange={(event) => setNumber(event.target.value)}
                />
              </Field>
              <Field
                label="External POS ID"
                hint="Для будущей кассовой интеграции"
              >
                <input
                  value={externalId}
                  onChange={(event) => setExternalId(event.target.value)}
                />
              </Field>
              <Field label="Примечание">
                <textarea
                  value={note}
                  onChange={(event) => setNote(event.target.value)}
                />
              </Field>
              <Field
                label={receipt.is_draft ? "Добавить фото" : "Заменить фото"}
              >
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
              </Field>
              {receipt.draft_accrual_available && file && (
                <label className="checkbox">
                  <input
                    type="checkbox"
                    checked={accrueOnCompletion}
                    onChange={(event) =>
                      setAccrueOnCompletion(event.target.checked)
                    }
                  />
                  Начислить баллы за эту покупку
                </label>
              )}
              <Button
                type="submit"
                disabled={busy || receipt.status === "cancelled"}
              >
                {receipt.is_draft && file
                  ? "Завершить чек"
                  : "Сохранить реквизиты"}
              </Button>
            </form>
          </Panel>
          <Panel>
            <h2>История изменений</h2>
            {receipt.revisions.map((revision) => (
              <div className="order-event" key={revision.revision}>
                <span>
                  Ревизия {revision.revision}:{" "}
                  {revision.changed_fields.join(", ")}
                </span>
                <small>{formatDateTime(revision.created_at)}</small>
              </div>
            ))}
          </Panel>
          {receipt.status === "active" && (
            <Button
              variant="danger"
              disabled={busy}
              onClick={() => void cancel()}
            >
              Отменить чек
            </Button>
          )}
        </div>
      )}
    </Page>
  );
}
