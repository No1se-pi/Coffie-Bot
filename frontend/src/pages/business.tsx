import { useState } from "react";
import { coffeeApi } from "../api/client";
import { useResource } from "../hooks/useResource";
import { Panel, Loader, ErrorState, Field } from "../components/ui";
import { formatMoney } from "../utils/format";

type Choice = { id: string; name: string };
export interface BusinessReport {
  start: string;
  end: string;
  previous: string;
  zone: string;
  boundary: number;
  dates: string[];
  staff: Choice[] | null;
  venues: Choice[] | null;
  totals:
    | {
        period: number;
        metric: string;
        n: number;
        amount: number;
        average: number;
      }[]
    | null;
  chart: { bucket: string; sales: number; visits: number }[] | null;
  rows:
    (Choice & { at_time: string; amount: number; purchases: number })[] | null;
  products: { name: string; quantity: number; amount: number }[] | null;
}
const metrics = [
  ["buyers", "Покупатели", "Один профиль учитывается один раз."],
  [
    "sales",
    "Покупки",
    "Подтверждённые операции с суммой, отдельные чеки и выполненные заказы.",
  ],
  [
    "sum",
    "Сумма покупок",
    "Суммы в программе, включая полную стоимость до списания баллов на кассе.",
  ],
  [
    "returning",
    "Вернувшиеся",
    "Покупали до начала периода в выбранном заведении или сети.",
  ],
  ["average", "Средний чек", "Сумма покупок, делённая на их количество."],
  [
    "new",
    "Новые покупатели",
    "Первая зарегистрированная покупка в выбранном заведении или сети.",
  ],
  ["repeat", "Купили повторно", "Минимум две покупки за выбранный период."],
  [
    "visits",
    "Посещения",
    "Отметки визита в программе, включая визиты без покупки.",
  ],
  ["earned", "За покупки", "Начисленные баллы без подарков за награды."],
  ["gifts", "Подарочные", "Приветственные баллы и бонусы за награды."],
  ["bulk", "Массовые", "Баллы по групповым начислениям."],
  [
    "restored",
    "Возвраты баллов",
    "Положительные компенсации при отмене списаний.",
  ],
  ["adjusted", "Корректировки", "Ручные изменения баланса со знаком."],
  ["spent", "Потрачено", "Списания и товары за баллы, без сгорания."],
  [
    "registered",
    "Регистрации",
    "Созданные профили без объединённых дублей. По всей сети.",
  ],
  [
    "active",
    "Активны в приложении",
    "Есть вход или последняя отметка активности в сохранённых сессиях. По всей сети, история неполная.",
  ],
] as const;
const types = {
  purchase_accrual: "Покупка с начислением",
  points_redemption: "Списание",
  receipt: "Отдельный чек",
  order: "Выполненный заказ",
  bulk_bonus: "Массовый бонус",
  welcome_bonus: "Приветственный бонус",
  operation_reversal: "Отмена",
  admin_adjustment: "Корректировка",
  points_product_purchase: "Товар за баллы",
  visit_mark: "Отметка визита",
};
const short = (iso: string) => iso.split("-").reverse().join(".");
function Trend({ report }: { report: BusinessReport }) {
  const [hour, setHour] = useState(false);
  const ticks = hour
    ? Array.from({ length: 24 }, (_, i) => String(i).padStart(2, "0"))
    : report.dates;
  const values = new Map(report.chart?.map((x) => [x.bucket, x]));
  const max = Math.max(
    1,
    ...ticks.map((t) =>
      Math.max(values.get(t)?.sales ?? 0, values.get(t)?.visits ?? 0),
    ),
  );
  return (
    <Panel>
      <h2>Покупки и посещения</h2>
      <div className="chip-row">
        {["По дням", "По часам"].map((label, i) => (
          <button
            key={label}
            className={"chip " + (hour === !!i ? "is-active" : "")}
            onClick={() => setHour(!!i)}
          >
            {label}
          </button>
        ))}
      </div>
      <p>Покупки · отметки визитов</p>
      <div className="business-trend">
        {ticks.map((t) => {
          const x = values.get(t);
          return (
            <div key={t}>
              <small>{hour ? t + ":00" : short(t).slice(0, 5)}</small>
              <span>
                <i style={{ width: (100 * (x?.sales ?? 0)) / max + "%" }} />
                <i style={{ width: (100 * (x?.visits ?? 0)) / max + "%" }} />
              </span>
              <b>
                {x?.sales ?? 0} · {x?.visits ?? 0}
              </b>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}
export function BusinessAnalytics({ days }: { days: number }) {
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [detail, show] = useState("");
  const [page, go] = useState(1);
  const resource = useResource(
    () =>
      coffeeApi.businessReport({
        days,
        ...filters,
        detail: detail || undefined,
        page,
      }),
    [filters, days, detail, page],
  );
  const d = resource.data;
  const total = (key: string, period = 0) =>
    d?.totals?.find((x) => x.period === period && x.metric === key);
  const value = (key: string, period: number) => {
    const sale = total("sales", period);
    if (key === "sum") return formatMoney(sale?.amount ?? 0);
    if (key === "average") return sale ? formatMoney(sale.average) : "—";
    const x = total(key, period);
    return (
      ["earned", "gifts", "bulk", "restored", "adjusted", "spent"].includes(key)
        ? (x?.amount ?? 0)
        : (x?.n ?? 0)
    ).toLocaleString("ru-RU");
  };
  return (
    <>
      <details className="business-filters">
        <summary>
          Период и фильтры {Object.keys(filters).length ? "· применены" : ""}
        </summary>
        <form
          className="form"
          onSubmit={(e) => {
            e.preventDefault();
            const fields = new FormData(e.currentTarget);
            const next: Record<string, string> = {};
            fields.forEach((v, k) => {
              if (v) next[k] = String(v);
            });
            setFilters(next);
            show("");
            go(1);
          }}
        >
          <div className="filter-grid">
            <Field label="С даты">
              <input type="date" name="start" min="2000-01-01" />
            </Field>
            <Field label="По дату включительно">
              <input type="date" name="end" min="2000-01-01" />
            </Field>
            {(["venues", "staff"] as const).map((key) => (
              <Field
                key={key}
                label={key === "venues" ? "Заведение" : "Сотрудник"}
              >
                <select name={key === "venues" ? "venue" : "staff"}>
                  <option value="">Все</option>
                  {d?.[key]?.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.name}
                    </option>
                  ))}
                </select>
              </Field>
            ))}
            <Field label="Операция">
              <select name="kind">
                <option value="">Все</option>
                {Object.entries(types).map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <button className="button">Применить фильтры</button>
          <button
            type="reset"
            onClick={() => {
              setFilters({});
              show("");
              go(1);
            }}
          >
            Сбросить
          </button>
        </form>
      </details>
      {resource.loading ? (
        <Loader />
      ) : resource.error ? (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      ) : (
        d && (
          <>
            <Panel>
              <h2>
                {short(d.start)} — {short(d.end)}
              </h2>
              <p>
                Только покупки, зарегистрированные в программе лояльности.
                Отмены исключены. Это не вся выручка кассы.
              </p>
              <details>
                <summary>Как учитываются чеки</summary>
                <p>
                  Начисление и списание, оформленные на кассе отдельно без общей
                  связи, считаются двумя покупками. Чек с привязанным
                  начислением и заказ с оплатой баллами учитываются один раз.
                  Заказы считаются по дате создания после выполнения.
                </p>
              </details>
              <small>
                День с {String(Math.floor(d.boundary / 60)).padStart(2, "0")}:
                {String(d.boundary % 60).padStart(2, "0")} · {d.zone}. Сравнение
                с предыдущими {d.dates.length} дн. с {short(d.previous)}.
                Текущий день может быть неполным.
              </small>
              {Object.keys(filters).length > 0 && (
                <p>
                  Записи без связи с выбранным сотрудником или заведением
                  исключены. Регистрации и активность учитывают всю сеть.
                </p>
              )}
            </Panel>
            <div className="metrics-grid metrics-grid--admin">
              {metrics.map(([key, label, help]) => {
                const id = ["sum", "average"].includes(key) ? "sales" : key;
                return (
                  <button
                    type="button"
                    className="metric business-card"
                    key={key}
                    onClick={() => {
                      go(1);
                      show(id);
                    }}
                  >
                    <span>{label}</span>
                    <strong>{value(key, 0)}</strong>
                    <small>Ранее {value(key, 1)}</small>
                    <small>{help}</small>
                  </button>
                );
              })}
            </div>
            {detail && (
              <dialog
                className="business-details"
                ref={(el) => {
                  if (el && !el.open) {
                    if (el.showModal) el.showModal();
                    else el.open = true;
                  }
                }}
                onCancel={() => show("")}
              >
                <button onClick={() => show("")}>Закрыть</button>
                <h2>{metrics.find((x) => x[0] === detail)?.[1]}</h2>
                {!d.rows?.length && <p>Нет записей за период</p>}
                {d.rows?.map((x) => (
                  <p key={x.id}>
                    <strong>{x.name}</strong> ·{" "}
                    {new Date(x.at_time).toLocaleString("ru-RU", {
                      timeZone: d.zone,
                    })}
                    <br />
                    {x.purchases
                      ? x.purchases + " × · " + formatMoney(x.amount)
                      : x.amount
                        ? x.amount + " балл."
                        : ""}
                    <br />
                    {x.id.length > 8 && <small>{x.id}</small>}
                  </p>
                ))}
                <button disabled={page === 1} onClick={() => go(page - 1)}>
                  Назад
                </button>{" "}
                {page}{" "}
                <button
                  disabled={page * 25 >= (total(detail)?.n ?? 0)}
                  onClick={() => go(page + 1)}
                >
                  Далее
                </button>
              </dialog>
            )}
            <Trend report={d} />
            <Panel>
              <h2>Популярные товары</h2>
              <p>Только выполненные заказы с известным составом, в штуках.</p>
              {d.products?.length ? (
                d.products.map((x, i) => (
                  <p key={i}>
                    {x.name} ·{" "}
                    <strong>
                      {x.quantity} шт. · {formatMoney(x.amount)}
                    </strong>
                  </p>
                ))
              ) : (
                <p>Нет данных о составе покупок</p>
              )}
            </Panel>
          </>
        )
      )}
    </>
  );
}
