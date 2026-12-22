import { useMemo, useState } from "react";
import { BusinessAnalytics } from "./business";
import { Link } from "react-router-dom";
import { coffeeApi } from "../api/client";
import type { NamedMetric } from "../api/types";
import {
  EmptyState,
  ErrorState,
  Loader,
  Metric,
  Page,
  Panel,
} from "../components/ui";
import { useResource } from "../hooks/useResource";
import { formatMoney } from "../utils/format";

function BarList({
  items,
  valueLabel = (item) => String(item.count),
}: {
  items: NamedMetric[];
  valueLabel?: (item: NamedMetric) => string;
}) {
  const maximum = Math.max(1, ...items.map((item) => item.count));
  if (!items.length)
    return (
      <EmptyState title="Пока нет данных" text="Выберите другой период." />
    );
  return (
    <div className="analytics-bars">
      {items.map((item) => (
        <div
          className="analytics-bars__row"
          key={`${item.id ?? "snapshot"}-${item.name}`}
        >
          <div>
            <strong>{item.name}</strong>
            <span>{valueLabel(item)}</span>
          </div>
          <div className="analytics-bars__track" aria-hidden="true">
            <span
              style={{ width: `${Math.max(3, (item.count / maximum) * 100)}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  );
}

function PlatformStats({ days }: { days: number }) {
  const stats = useResource(() => coffeeApi.platformStats(days), [days]);
  const labels: Record<string, string> = {
    all: "Все платформы",
    telegram: "Telegram",
    browser: "Браузер",
    pwa: "Установленное приложение",
    unknown: "Не определено",
    network: "Связь",
    failed: "Запрос",
    auth_error: "Вход",
    camera: "Камера",
    timeout: "Время ожидания",
    chunk: "Загрузка приложения",
    react: "Интерфейс",
    exception: "Ошибка приложения",
    rejected: "Обработка запроса",
  };
  return (
    <details className="panel">
      <summary>Платформы и качество работы</summary>
      <p>
        За {days} дней. Считаем пользователей с зафиксированной активностью один
        раз в общем итоге. Входы — выданные сеансы, гостевые открытия могут
        повторяться.
      </p>
      {stats.loading && <Loader />}
      {stats.error && <ErrorState error={stats.error} onRetry={stats.reload} />}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit,minmax(min(100%,240px),1fr))",
          gap: 12,
        }}
      >
        {stats.data?.items.map((r) => (
          <article key={r.platform} className="panel">
            <h3>{labels[r.platform]}</h3>
            {[
              ["Пользователи", r.users],
              ["Входы", r.sessions],
              ["Регистрации", r.registrations],
              ["Ошибки входа", r.failures],
              ["Гостевые открытия", r.guests],
              ["Создано заказов", r.orders],
              ["Операции кассы", r.operations],
              [
                "Загрузка, средняя",
                r.mean_ms == null ? "—" : r.mean_ms + " мс",
              ],
              ["Загрузка, p95", r.p95_ms == null ? "—" : r.p95_ms + " мс"],
            ].map(([label, count]) => (
              <div
                key={label}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 8,
                  paddingBlock: 5,
                }}
              >
                <span>{label}</span>
                <strong>{count}</strong>
              </div>
            ))}
          </article>
        ))}
      </div>
      <p className="muted">
        Учитываются новые события с указанием платформы. Касса — прямые
        начисления и списания. Загрузка измеряется до входа, p95 — время для 95%
        замеров. Это выборка диагностики, не финансовый отчёт.
      </p>
      {stats.data?.errors.map((e) => (
        <p key={[e.platform, e.kind, e.build].join("-")}>
          {labels[e.platform]} · {e.build} · {labels[e.kind]} — {e.total}
        </p>
      ))}
    </details>
  );
}
export function AdminAnalyticsPage() {
  const [days, setDays] = useState(30);
  const resource = useResource(() => coffeeApi.getAdminAnalytics(days), [days]);
  const maximumOrders = useMemo(
    () =>
      Math.max(
        1,
        ...(resource.data?.orders_by_day ?? []).map((item) => item.orders),
      ),
    [resource.data],
  );
  return (
    <Page title="Аналитика" eyebrow="Покупки и гости">
      <Panel>
        <div className="section-heading">
          <h2>Период</h2>
          <div className="chip-row chip-row--compact">
            {[7, 30, 90].map((value) => (
              <button
                className={`chip ${days === value ? "is-active" : ""}`}
                key={value}
                onClick={() => setDays(value)}
              >
                {value} дней
              </button>
            ))}
          </div>
        </div>
      </Panel>
      {!coffeeApi.isDemo && <PlatformStats days={days} />}
      {coffeeApi.isDemo ? (
        <Panel>
          Для отчёта о покупках подключите сервер с данными программы.
        </Panel>
      ) : (
        <BusinessAnalytics key={days} days={days} />
      )}
      <details>
        <summary>
          Другие показатели по всей сети за последние {days} дней
        </summary>
        {resource.loading && <Loader />}
        {resource.error && (
          <ErrorState error={resource.error} onRetry={resource.reload} />
        )}
        {resource.data && (
          <>
            <div className="metrics-grid metrics-grid--admin">
              <Metric
                value={resource.data.subscriptions.uses}
                label="использований абонементов"
              />
              <Metric
                value={resource.data.receipts.created}
                label="ручных чеков"
              />
              <Metric
                value={resource.data.delivery.completed}
                label="доставок завершено"
              />
              <Metric
                value={resource.data.receipts.suspicious}
                label="подозрительных чеков"
                tone="warning"
              />
            </div>
            <Panel>
              <h2>Заказы по дням</h2>
              <div
                className="daily-chart"
                aria-label="Количество заказов по дням"
              >
                {resource.data.orders_by_day.map((item) => (
                  <div
                    className="daily-chart__column"
                    key={item.day}
                    title={`${item.day}: ${item.orders}`}
                  >
                    <span
                      style={{
                        height: `${Math.max(3, (item.orders / maximumOrders) * 100)}%`,
                      }}
                      aria-hidden="true"
                    />
                    <small>{item.day.slice(5)}</small>
                  </div>
                ))}
              </div>
            </Panel>
            <div className="analytics-grid">
              <Panel>
                <h2>По заведениям</h2>
                <BarList
                  items={resource.data.orders_by_venue}
                  valueLabel={(item) =>
                    `${item.count} · ${formatMoney(item.amount_minor)}`
                  }
                />
              </Panel>
              <Panel>
                <h2>Позиции в незакрытых и завершённых заказах</h2>
                <BarList items={resource.data.popular_items} />
              </Panel>
              <Panel>
                <h2>Использование акций</h2>
                <BarList
                  items={resource.data.promotion_usage}
                  valueLabel={(item) =>
                    `${item.count} · скидка ${formatMoney(item.amount_minor)}`
                  }
                />
              </Panel>
              <Panel>
                <h2>Активность сотрудников</h2>
                <BarList
                  items={resource.data.employee_activity}
                  valueLabel={(item) => `${item.count} действий`}
                />
              </Panel>
            </div>
          </>
        )}
      </details>
    </Page>
  );
}

const helpSections = [
  [
    "Начисления на согласовании",
    "В обзоре проверьте клиента, точку, сумму покупки и баллы. Выберите решение и подтвердите его. Свои заявки передайте другому администратору.",
    "/admin",
  ],
  [
    "Чаевые сотрудника",
    "Сотрудник добавляет ссылку HTTPS и QR в своём профиле. Проверьте реквизиты в разделе «Сотрудники» и одобрите публикацию. Должность задаётся отдельно.",
    "/admin/staff",
  ],
  [
    "Бонусы сотрудников",
    "Откройте карточку сотрудника, проверьте лимит и доступные позиции. Подключайте только согласованные условия. Остаток виден сотруднику в меню.",
    "/admin/staff",
  ],
  [
    "Смена и отзывы",
    "Выберите заведение и укажите время смены бариста. Перед публикацией проверьте отзыв и выбранных сотрудников.",
    "/admin/reviews",
  ],
  [
    "Добавить сотрудника",
    "Откройте «Сотрудники», создайте приглашение, выберите роль и только необходимые права.",
    "/admin/staff",
  ],
  [
    "Создать акцию",
    "В «Контенте» создайте акцию, затем настройте период, приоритет и правила расчёта в «Ценообразовании».",
    "/admin/menu",
  ],
  [
    "Добавить товар и варианты",
    "Создайте категорию и товар в «Контенте», затем свяжите группы модификаторов с нужными позициями.",
    "/admin/menu",
  ],
  [
    "Найти клиента",
    "Ищите по имени, username, Telegram ID или короткому коду карты. В карточке доступны история и безопасные действия.",
    "/admin/users",
  ],
  [
    "Начислить бонус",
    "Для одного клиента используйте корректировку с preview. Для списка — «Массовые бонусы» с обязательным подтверждением.",
    "/admin/bulk-bonus",
  ],
  [
    "Обработать заказ",
    "В «Заказах» откройте заказ, проверьте состав и последовательно меняйте разрешённые статусы.",
    "/staff/orders",
  ],
  [
    "Назначить курьера",
    "В разделе «Доставка» выберите доступного курьера. Курьер увидит только разрешённые данные заказа.",
    "/admin/delivery",
  ],
  [
    "Создать абонемент",
    "Создайте шаблон, ограничьте его заведениями/категориями/товарами и выдайте клиенту.",
    "/admin/subscriptions",
  ],
  [
    "Проверить чек",
    "В «Чеках» видны фото, правки и риск-флаги. История ревизий не перезаписывается.",
    "/staff/receipts",
  ],
  [
    "Проверить подозрительное событие",
    "Откройте «События» и примените фильтр подозрительных действий. Записи аудита неизменяемы.",
    "/admin/events",
  ],
] as const;

export function AdminHelpPage() {
  return (
    <Page title="Помощь" eyebrow="Короткие рабочие инструкции">
      <Panel>
        <p className="muted">
          Все критические действия проверяются backend. Не передавайте
          сессионный токен, Telegram init data и доступ к аккаунту другим людям.
        </p>
      </Panel>
      <div className="help-grid">
        {helpSections.map(([title, text, to]) => (
          <Panel key={title}>
            <h2>{title}</h2>
            <p>{text}</p>
            <Link className="text-link" to={to}>
              Открыть раздел →
            </Link>
          </Panel>
        ))}
      </div>
    </Page>
  );
}
