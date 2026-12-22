import { displayed } from "../diagnostics";
import { Diagnostics } from "../components/Diagnostics";
import {
  useContext,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
} from "react";
import { Link, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { coffeeApi, createIdempotencyKey } from "../api/client";
import type {
  HistoryType,
  MenuItem,
  PassPurchase,
  PassTemplate,
  PointsMenuPurchase,
  Reward,
  StaffBenefits,
} from "../api/types";
import { AuthContext } from "../auth/AuthContext";
import { useResource } from "../hooks/useResource";
import { formatDate, formatDateTime, formatMoney } from "../utils/format";
import { Install } from "../install";
import { VenueSelector, useVenueSelection } from "../components/VenueSelector";
import { useCart } from "../components/CartContext";
import { MySubscriptionsSection } from "./engagement";
import {
  Avatar,
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Field,
  Loader,
  Page,
  Panel,
  Progress,
} from "../components/ui";

export function getTimeGreeting(date = new Date()): string {
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) return "Доброе утро";
  if (hour >= 12 && hour < 18) return "Добрый день";
  if (hour >= 18 && hour < 23) return "Добрый вечер";
  return "Доброй ночи";
}

export function HomePage() {
  const resource = useResource(coffeeApi.getHome, [], true);
  useEffect(() => {
    if (resource.data && !resource.loading && !resource.error)
      displayed("balance", resource.data.card);
  }, [resource.data, resource.loading, resource.error]);
  const [newsIndex, setNewsIndex] = useState(0);
  const [reminderError, setReminderError] = useState<Error | null>(null);
  const [reminderBusy, setReminderBusy] = useState(false);
  const dismissReminder = async () => {
    setReminderBusy(true);
    setReminderError(null);
    try {
      await coffeeApi.dismissPhoneQrReminder();
      await resource.reload();
    } catch (reason) {
      setReminderError(
        reason instanceof Error
          ? reason
          : new Error("Не удалось закрыть напоминание"),
      );
    } finally {
      setReminderBusy(false);
    }
  };
  const venueResource = useResource(coffeeApi.getVenues);
  const venueSelection = useVenueSelection(venueResource.data?.items ?? null);
  const greeting = getTimeGreeting();
  const customerName = resource.data?.card.display_name.trim().split(/\s+/)[0];
  const highlightedReward = resource.data?.active_rewards[0];
  return (
    <Page
      title={customerName ? `${greeting}, ${customerName}` : greeting}
      eyebrow="Ваша кофейня"
      action={
        <Link className="button button--secondary" to="/loyalty">
          Баллы
        </Link>
      }
    >
      {resource.loading && <Loader />}
      {resource.data?.card.phone_qr_reminder && (
        <Panel>
          <h2>Телефон и QR-карта</h2>
          <p>{resource.data.card.phone_qr_reminder}</p>
          <div className="action-row">
            <Link to="/profile" className="button button--primary">
              Открыть профиль
            </Link>
            <Link to="/card" className="button button--secondary">
              Открыть QR-карту
            </Link>
            <Button
              variant="ghost"
              disabled={reminderBusy}
              onClick={() => void dismissReminder()}
            >
              Понятно
            </Button>
          </div>
          {reminderError && <ErrorState error={reminderError} compact />}
        </Panel>
      )}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {venueResource.error && (
        <ErrorState
          error={venueResource.error}
          onRetry={venueResource.reload}
          compact
        />
      )}
      {venueResource.data && venueResource.data.items.length > 0 && (
        <>
          <Link className="current-venue" to="/restaurants">
            <span aria-hidden="true">⌖</span>
            <span>
              <small>Сейчас выбрано</small>
              <strong>
                {venueResource.data.items.find(
                  (venue) => venue.id === venueSelection.selectedVenueId,
                )?.name ?? "Выбрать ресторан"}
              </strong>
            </span>
            <b aria-hidden="true">›</b>
          </Link>
          <label className="sr-only">
            Заведение
            <select
              value={venueSelection.selectedVenueId ?? ""}
              onChange={(event) =>
                venueSelection.selectVenue(event.target.value)
              }
            >
              {venueResource.data.items.map((venue) => (
                <option key={venue.id} value={venue.id}>
                  {venue.name}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
      {resource.data && (resource.loading || resource.error) && (
        <p role="status">Баланс устарел. Дождитесь обновления.</p>
      )}
      {resource.data && !resource.loading && !resource.error && (
        <>
          {resource.data.card.phone_linked === false && (
            <Panel>
              <p>
                Получали баллы по телефону? Сейчас показан только баланс
                Telegram. Подтвердите свой номер, чтобы подключить прежнюю
                карту.
              </p>
              <Link className="button button--primary" to="/profile">
                Подтвердить телефон
              </Link>
            </Panel>
          )}
          <Panel className="hero-card">
            <div className="hero-card__copy">
              <span>Ваш баланс</span>
              <strong>{resource.data.card.balance_points}</strong>
              <small>{resource.data.card.currency_name}</small>
            </div>
            <Link
              className="qr-shortcut"
              to="/card"
              aria-label="Открыть мой QR"
            >
              <QRCodeSVG
                value={resource.data.card.qr_payload}
                size={76}
                level="M"
                marginSize={1}
                title="Мой QR-код"
              />
              <span>Показать QR</span>
            </Link>
          </Panel>

          {(resource.data.card.visits_enabled ||
            resource.data.card.stamps_enabled) && (
            <Panel>
              <div className="section-heading">
                <h2>До следующей награды</h2>
                <Link to="/rewards">Все награды</Link>
              </div>
              {resource.data.card.visits_enabled && (
                <Progress
                  value={resource.data.card.visit_streak}
                  max={resource.data.card.visit_goal}
                  label="Посещения подряд"
                />
              )}
              {resource.data.card.stamps_enabled && (
                <Progress
                  value={resource.data.card.stamps}
                  max={resource.data.card.stamp_goal}
                  label="Штампы"
                />
              )}
            </Panel>
          )}

          <section>
            <div className="section-heading">
              <h2>Новости и акции</h2>
              <Link to="/more">Смотреть все</Link>
            </div>
            {resource.data.promotions.length ||
            (resource.data.subscription_products?.length ?? 0) ? (
              <div
                className="horizontal-cards"
                onScroll={(event) => {
                  const list = event.currentTarget;
                  const left = list.getBoundingClientRect().left;
                  const cards = Array.from(list.children);
                  const index = cards.findIndex(
                    (card) =>
                      card.getBoundingClientRect().right >
                      left + card.getBoundingClientRect().width / 2,
                  );
                  if (index >= 0) setNewsIndex(index);
                }}
              >
                {resource.data.promotions.map((promotion) => (
                  <article className="promo-card" key={promotion.id}>
                    {promotion.image_url && (
                      <img src={promotion.image_url} alt="" />
                    )}
                    <div className="promo-card__body">
                      <Badge tone="accent">
                        {promotion.material_type === "news"
                          ? "Новость"
                          : promotion.material_type === "greeting"
                            ? "Поздравление"
                            : promotion.pricing_enabled
                              ? "Спецпредложение"
                              : "Акция"}
                      </Badge>
                      <h3>{promotion.title}</h3>
                      {promotion.text.length > 160 && (
                        <p>{promotion.text.slice(0, 157).trimEnd()}…</p>
                      )}
                      <details>
                        <summary>Подробнее</summary>
                        <p>{promotion.text}</p>
                        {promotion.button_url &&
                          /^https?:\/\//i.test(promotion.button_url) && (
                            <a
                              href={promotion.button_url}
                              target="_blank"
                              rel="noreferrer"
                            >
                              {promotion.button_label || "Открыть ссылку"}
                            </a>
                          )}
                      </details>
                    </div>
                  </article>
                ))}
                {resource.data.subscription_products?.map((pass) => (
                  <article
                    className="promo-card promo-card--subscription"
                    key={`subscription-${pass.id}`}
                  >
                    {pass.image_url && <img src={pass.image_url} alt="" />}
                    <div className="promo-card__body">
                      <Badge tone="accent">Абонемент</Badge>
                      <h3>{pass.name}</h3>
                      <p>{pass.description}</p>
                      <div className="promo-card__footer">
                        <strong>{formatMoney(pass.price_minor)}</strong>
                        <span>
                          {pass.total_uses} использований · {pass.validity_days}{" "}
                          дней
                        </span>
                      </div>
                      <Link
                        className="button button--secondary"
                        to="/menu#subscriptions"
                      >
                        Подробнее
                      </Link>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <EmptyState
                title="Новостей и акций пока нет"
                text="Мы сообщим, когда появится что-то вкусное."
              />
            )}
            {resource.data.promotions.length +
              (resource.data.subscription_products?.length ?? 0) >
              1 && (
              <p className="muted" aria-label="Позиция в карусели">
                {Math.min(
                  newsIndex + 1,
                  resource.data.promotions.length +
                    (resource.data.subscription_products?.length ?? 0),
                )}{" "}
                /{" "}
                {resource.data.promotions.length +
                  (resource.data.subscription_products?.length ?? 0)}
              </p>
            )}
          </section>

          {highlightedReward && (
            <Panel
              className={`reward-highlight ${
                highlightedReward.qr_payload ? "reward-highlight--with-qr" : ""
              }`}
            >
              <div className="reward-highlight__copy">
                <Badge tone="success">Можно использовать</Badge>
                <h2>{highlightedReward.title}</h2>
                <p>{highlightedReward.description}</p>
                {highlightedReward.qr_payload && (
                  <small>Покажите этот QR-код бариста.</small>
                )}
                <Link className="text-link" to="/rewards">
                  Все награды
                </Link>
              </div>
              {highlightedReward.qr_payload && (
                <div
                  className="reward-highlight__qr"
                  data-testid="home-reward-qr"
                >
                  <div className="qr-frame">
                    <QRCodeSVG
                      value={highlightedReward.qr_payload}
                      size={132}
                      level="M"
                      marginSize={2}
                      title={`QR-код награды ${highlightedReward.title}`}
                    />
                  </div>
                </div>
              )}
            </Panel>
          )}
        </>
      )}
    </Page>
  );
}

export function CardPage() {
  const resource = useResource(coffeeApi.getCard, [], true);
  useEffect(() => {
    if (resource.data && !resource.loading && !resource.error)
      displayed("balance", resource.data);
  }, [resource.data, resource.loading, resource.error]);
  return (
    <Page
      title="Мой QR"
      eyebrow="Покажите бариста"
      action={
        <Button
          variant="ghost"
          onClick={() => void resource.reload()}
          disabled={resource.loading}
          aria-label="Обновить QR"
        >
          ↻
        </Button>
      }
    >
      {resource.loading && <Loader label="Готовим QR…" />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {resource.data && (resource.loading || resource.error) && (
        <p role="status">Данные карты устарели. Дождитесь обновления.</p>
      )}
      {resource.data && !resource.error && !resource.loading && (
        <>
          <Panel
            className={`loyalty-card ${resource.data.blocked ? "loyalty-card--blocked" : ""}`}
          >
            <div className="loyalty-card__top">
              <span>Мой QR-код</span>
              <Badge tone={resource.data.blocked ? "danger" : "success"}>
                {resource.data.blocked ? "Заблокирована" : "Активна"}
              </Badge>
            </div>
            <div className="qr-frame" data-testid="customer-card-qr">
              <QRCodeSVG
                value={resource.data.qr_payload}
                size={210}
                level="M"
                marginSize={2}
                title="Мой персональный QR-код"
              />
            </div>
            <strong className="card-owner">{resource.data.display_name}</strong>
            <span
              className="short-code"
              aria-label={`Короткий код ${resource.data.short_code}`}
            >
              {resource.data.short_code}
            </span>
            <div className="loyalty-card__balance">
              <span>Баланс</span>
              <strong>{resource.data.balance_points}</strong>
              <small>{resource.data.currency_name}</small>
            </div>
          </Panel>
          <div className="notice">
            <span aria-hidden="true">i</span>
            <p>
              Не пересылайте QR-код другим людям. Сканирование только находит
              ваш профиль — операцию всегда подтверждает сотрудник.
            </p>
          </div>
          <p className="updated">
            Обновлено {formatDateTime(resource.data.updated_at)}
          </p>
        </>
      )}
    </Page>
  );
}

const historyFilters: Array<{ value: "" | HistoryType; label: string }> = [
  { value: "", label: "Все" },
  { value: "purchase_accrual", label: "Начисления" },
  { value: "points_redemption", label: "Списания" },
  { value: "visit_mark", label: "Посещения" },
  { value: "reward_created", label: "Награды" },
];

export function HistoryPage() {
  const [filter, setFilter] = useState<"" | HistoryType>("");
  const resource = useResource(
    () => coffeeApi.getHistory(filter || undefined),
    [filter],
  );
  return (
    <Page title="История" eyebrow="Баланс, визиты и награды">
      <div className="chip-row" role="group" aria-label="Фильтр истории">
        {historyFilters.map((item) => (
          <button
            key={item.value}
            className={`chip ${filter === item.value ? "is-active" : ""}`}
            onClick={() => setFilter(item.value)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {resource.loading && <Loader />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {resource.data &&
        (resource.data.items.length ? (
          <div className="timeline">
            {resource.data.items.map((item) => (
              <article className="timeline-item" key={item.id}>
                <span
                  className={`timeline-item__mark timeline-item__mark--${item.delta_points && item.delta_points < 0 ? "minus" : "plus"}`}
                  aria-hidden="true"
                >
                  {item.delta_points
                    ? item.delta_points > 0
                      ? "+"
                      : "−"
                    : "·"}
                </span>
                <div>
                  <h2>{item.description}</h2>
                  <p>{formatDateTime(item.created_at)}</p>
                  {item.status !== "completed" && (
                    <Badge tone="warning">
                      {item.status === "pending"
                        ? "На подтверждении"
                        : "Отменена"}
                    </Badge>
                  )}
                </div>
                {item.delta_points != null && (
                  <strong
                    className={item.delta_points >= 0 ? "positive" : "negative"}
                  >
                    {item.delta_points > 0 ? "+" : ""}
                    {item.delta_points}
                  </strong>
                )}
              </article>
            ))}
          </div>
        ) : (
          <EmptyState
            title="Здесь пока пусто"
            text="Операции выбранного типа появятся после визита."
          />
        ))}
    </Page>
  );
}

const rewardTabs: Array<{ value: Reward["status"]; label: string }> = [
  { value: "active", label: "Активные" },
  { value: "redeemed", label: "Использованные" },
  { value: "expired", label: "Истёкшие" },
];

export function RewardsPage() {
  const [status, setStatus] = useState<Reward["status"]>("active");
  const resource = useResource(() => coffeeApi.getRewards(status), [status]);
  return (
    <Page title="Награды" eyebrow="Ваши приятные бонусы">
      <div className="segmented" role="tablist" aria-label="Статус награды">
        {rewardTabs.map((tab) => (
          <button
            role="tab"
            aria-selected={status === tab.value}
            key={tab.value}
            className={status === tab.value ? "is-active" : ""}
            onClick={() => setStatus(tab.value)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      {resource.loading && <Loader />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {resource.data &&
        (resource.data.items.length ? (
          <div className="card-list">
            {resource.data.items.map((reward) => (
              <Panel
                key={reward.id}
                className={`reward-card reward-card--${reward.status}`}
              >
                <div className="reward-card__icon" aria-hidden="true">
                  ◇
                </div>
                <div className="reward-card__details">
                  <Badge
                    tone={reward.status === "active" ? "success" : "neutral"}
                  >
                    {reward.status === "active"
                      ? `До ${formatDate(reward.expires_at)}`
                      : reward.status === "redeemed"
                        ? "Использована"
                        : "Срок истёк"}
                  </Badge>
                  <h2>{reward.title}</h2>
                  <p>{reward.description}</p>
                </div>
                {reward.status === "active" && reward.qr_payload && (
                  <div
                    className="reward-card__redemption"
                    data-testid="reward-card-redemption"
                  >
                    <div className="qr-frame">
                      <QRCodeSVG
                        value={reward.qr_payload}
                        size={180}
                        level="M"
                        marginSize={2}
                        title={`QR-код награды ${reward.title}`}
                      />
                    </div>
                    <small>
                      Покажите QR бариста. Награда погашается только после
                      вашего подтверждения.
                    </small>
                  </div>
                )}
              </Panel>
            ))}
          </div>
        ) : (
          <EmptyState
            title="Наград пока нет"
            text="Продолжайте заглядывать к нам — прогресс уже сохраняется."
          />
        ))}
      <MySubscriptionsSection />
    </Page>
  );
}

export function RestaurantsPage() {
  const venues = useResource(coffeeApi.getVenues);
  const contacts = useResource(coffeeApi.getContacts);
  const selection = useVenueSelection(venues.data?.items ?? null);
  return (
    <Page title="Рестораны" eyebrow="Выберите бренд и точку">
      {venues.loading && <Loader />}
      {venues.error && (
        <ErrorState error={venues.error} onRetry={venues.reload} />
      )}
      <div className="restaurant-grid">
        {venues.data?.items.map((venue, index) => {
          const locations = (contacts.data?.locations ?? []).filter(
            (location) => location.venue_id === venue.id,
          );
          return (
            <Link
              className={`restaurant-card restaurant-card--${index % 4}`}
              key={venue.id}
              to={`/restaurants/${venue.id}`}
              onClick={() => selection.selectVenue(venue.id)}
            >
              {locations[0]?.image_url ? (
                <img src={locations[0].image_url} alt="" />
              ) : venue.logo_url ? (
                <img
                  className="restaurant-card__logo-bg"
                  src={venue.logo_url}
                  alt=""
                />
              ) : null}
              <span className="restaurant-card__shade" />
              <span className="restaurant-card__content">
                {venue.logo_url && <img src={venue.logo_url} alt="" />}
                <span>
                  <strong>{venue.name}</strong>
                  <small>
                    {locations.length
                      ? `${locations.length} точек`
                      : venue.description || "Меню и адреса"}
                  </small>
                </span>
                <b aria-hidden="true">›</b>
              </span>
            </Link>
          );
        })}
      </div>
    </Page>
  );
}

export function VenueDetailPage() {
  const { venueId = "" } = useParams();
  const venues = useResource(coffeeApi.getVenues);
  const contacts = useResource(coffeeApi.getContacts);
  const menu = useResource(() => coffeeApi.getMenu(venueId), [venueId]);
  const selection = useVenueSelection(venues.data?.items ?? null);
  const venue = venues.data?.items.find((value) => value.id === venueId);
  const locations = (contacts.data?.locations ?? []).filter(
    (location) => location.venue_id === venueId,
  );
  const featured = (menu.data?.items ?? [])
    .filter((item) => item.visible && item.available)
    .slice(0, 6);
  return (
    <Page
      title={venue?.name ?? "Ресторан"}
      eyebrow="Меню и физические точки"
      action={
        <Link className="button button--secondary" to="/restaurants">
          Все рестораны
        </Link>
      }
    >
      {(venues.loading || contacts.loading || menu.loading) && <Loader />}
      {venue && (
        <Panel className="restaurant-hero">
          {venue.logo_url && <img src={venue.logo_url} alt="" />}
          <div>
            <h2>{venue.name}</h2>
            <p>
              {venue.description || "Выберите блюда и удобную точку получения."}
            </p>
          </div>
          <Link
            className="button button--primary"
            to="/menu"
            onClick={() => selection.selectVenue(venue.id)}
          >
            Открыть меню
          </Link>
        </Panel>
      )}
      {featured.length > 0 && (
        <section>
          <div className="section-heading">
            <h2>Популярное в меню</h2>
            <Link to="/menu">Смотреть всё</Link>
          </div>
          <div className="restaurant-menu-preview">
            {featured.map((item) => (
              <article key={item.id}>
                {item.image_url ? (
                  <img src={item.image_url} alt="" />
                ) : (
                  <span>☕</span>
                )}
                <strong>{item.name}</strong>
                <small>{formatMoney(item.price_minor)}</small>
              </article>
            ))}
          </div>
        </section>
      )}
      <section>
        <h2>Точки</h2>
        <div className="location-catalog">
          {locations.map((location) => (
            <article key={location.id}>
              {location.image_url && <img src={location.image_url} alt="" />}
              <div>
                <h3>{location.name}</h3>
                <p>{location.address}</p>
                <small>{location.hours}</small>
              </div>
              {location.map_url && (
                <a href={location.map_url} target="_blank" rel="noreferrer">
                  На карте
                </a>
              )}
            </article>
          ))}
        </div>
        {!locations.length && (
          <EmptyState
            title="Точки пока не опубликованы"
            text="Адреса появятся здесь."
          />
        )}
      </section>
    </Page>
  );
}

export function MenuPage({ guest = false }: { guest?: boolean } = {}) {
  const auth = useContext(AuthContext);
  const actor = auth?.actor;
  const employee = actor && ["staff", "admin", "owner"].includes(actor.role);
  const benefits = useResource(
    () =>
      employee
        ? coffeeApi.getStaffBenefits()
        : Promise.resolve<StaffBenefits>({
            enabled: false,
            monthly_points: 3000,
            all_items: true,
            item_ids: [],
            balance_points: 0,
            expires_at: null,
          }),
    [actor?.role],
  );
  const [benefitMode, setBenefitMode] = useState(false);
  const venues = useResource(coffeeApi.getVenues);
  const venueSelection = useVenueSelection(venues.data?.items ?? null);
  const resource = useResource(
    () => coffeeApi.getMenu(venueSelection.selectedVenueId),
    [venueSelection.selectedVenueId],
  );
  const cart = useCart();
  const passProducts = useResource(
    () =>
      guest
        ? Promise.resolve({ items: [] })
        : coffeeApi.getSubscriptionProducts(),
    [guest],
  );
  const [category, setCategory] = useState<string>("");
  const [configuring, setConfiguring] = useState<MenuItem | null>(null);
  const [selectedModifiers, setSelectedModifiers] = useState<
    Record<string, number>
  >({});
  const [configurationError, setConfigurationError] = useState<string | null>(
    null,
  );
  const [buying, setBuying] = useState<MenuItem | null>(null);
  const [purchase, setPurchase] = useState<PointsMenuPurchase | null>(null);
  const [purchaseKey, setPurchaseKey] = useState("");
  const [purchaseError, setPurchaseError] = useState<string | null>(null);
  const [purchasing, setPurchasing] = useState(false);
  const [buyingPass, setBuyingPass] = useState<PassTemplate | null>(null);
  const [passPurchase, setPassPurchase] = useState<PassPurchase | null>(null);
  const [passPayment, setPassPayment] = useState<"cash" | "card_on_receipt">(
    "card_on_receipt",
  );
  const visibleItems = useMemo(
    () =>
      resource.data?.items.filter(
        (item) =>
          item.visible &&
          item.available &&
          (!category || item.category_id === category),
      ) ?? [],
    [resource.data, category],
  );
  const closePurchaseFlow = () => {
    if (purchasing) return;
    setBuying(null);
    setPurchase(null);
    setPurchaseKey("");
    setPurchaseError(null);
  };
  useEffect(() => {
    if (!buying && !purchase && !configuring) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || purchasing) return;
      setBuying(null);
      setPurchase(null);
      setPurchaseKey("");
      setPurchaseError(null);
      setConfiguring(null);
      setConfigurationError(null);
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [buying, purchase, configuring, purchasing]);
  const startConfiguration = (item: MenuItem) => {
    setBenefitMode(false);
    if (!item.modifier_groups?.length) {
      cart.add(item, []);
      return;
    }
    setSelectedModifiers({});
    setConfigurationError(null);
    setConfiguring(item);
  };
  const addConfiguredItem = async () => {
    if (!configuring) return;
    for (const group of configuring.modifier_groups ?? []) {
      const selected = group.options.reduce(
        (sum, option) => sum + (selectedModifiers[option.id] ?? 0),
        0,
      );
      if (selected < group.min_selections || selected > group.max_selections) {
        setConfigurationError(
          `${group.name}: выберите от ${group.min_selections} до ${group.max_selections}`,
        );
        return;
      }
    }
    const options = (configuring.modifier_groups ?? []).flatMap((group) =>
      group.options
        .filter((option) => (selectedModifiers[option.id] ?? 0) > 0)
        .map((option) => ({
          option_id: option.id,
          quantity: selectedModifiers[option.id] ?? 1,
          name: option.name,
          price: option.price_delta_minor,
        })),
    );
    if (benefitMode) {
      setPurchasing(true);
      setConfigurationError(null);
      try {
        setPurchase(
          await coffeeApi.purchaseStaffBenefit(
            configuring.id,
            options.map((option) => ({
              option_id: option.option_id,
              quantity: option.quantity,
            })),
            purchaseKey,
          ),
        );
        setConfiguring(null);
        await benefits.reload();
      } catch (reason) {
        setConfigurationError(
          reason instanceof Error
            ? reason.message
            : "Не удалось купить за бонусы сотрудника",
        );
      } finally {
        setPurchasing(false);
      }
      return;
    }
    cart.add(configuring, options);
    setConfiguring(null);
  };
  const confirmPointsPurchase = async () => {
    if (!buying) return;
    setPurchasing(true);
    setPurchaseError(null);
    try {
      setPurchase(
        await coffeeApi.purchaseMenuItemWithPoints(buying.id, purchaseKey),
      );
      setBuying(null);
    } catch (reason) {
      setPurchaseError(
        reason instanceof Error ? reason.message : "Не удалось купить награду",
      );
    } finally {
      setPurchasing(false);
    }
  };
  const confirmPassPurchase = async () => {
    if (!buyingPass) return;
    setPurchasing(true);
    setPurchaseError(null);
    try {
      const created = await coffeeApi.purchaseSubscription(
        buyingPass.id,
        passPayment,
      );
      setPassPurchase(created);
      setBuyingPass(null);
    } catch (reason) {
      setPurchaseError(
        reason instanceof Error
          ? reason.message
          : "Не удалось оформить абонемент",
      );
    } finally {
      setPurchasing(false);
    }
  };
  return (
    <Page title="Меню" eyebrow="Что приготовим сегодня">
      {benefits.data?.enabled && (
        <Panel>
          <h2>Бонусы сотрудника: {benefits.data.balance_points}</h2>
          <p>
            Лимит — {benefits.data.monthly_points} в месяц. 1 бонус = 1 ₽.
            Остаток сгорает{" "}
            {benefits.data.expires_at
              ? formatDate(benefits.data.expires_at)
              : "в конце месяца"}
            .
          </p>
        </Panel>
      )}
      {employee &&
        auth?.activeRole !== "customer" &&
        benefits.data &&
        !benefits.data.enabled && (
          <p className="muted">
            {benefits.data.unavailable_reason === "staff_inactive"
              ? "Доступ сотрудника приостановлен."
              : benefits.data.unavailable_reason === "policy_disabled"
                ? "Владелец отключил бонусы сотрудника."
                : "Бонусы сотрудника не подключены. Настроить их может владелец."}
          </p>
        )}
      {employee && benefits.error && (
        <ErrorState error={benefits.error} onRetry={benefits.reload} compact />
      )}
      {guest && venues.data && (
        <details className="guest-venues">
          <summary>
            Заведение ·{" "}
            {venues.data.items.find(
              (v) => v.id === venueSelection.selectedVenueId,
            )?.name ?? "Выбрать"}
          </summary>
          <VenueSelector
            venues={venues.data.items}
            selectedVenueId={venueSelection.selectedVenueId}
            onSelect={venueSelection.selectVenue}
          />
        </details>
      )}
      {!guest && venues.data && venues.data.items.length > 0 && (
        <Link className="current-venue" to="/restaurants">
          <span aria-hidden="true">⌖</span>
          <span>
            <small>Меню ресторана</small>
            <strong>
              {venues.data.items.find(
                (venue) => venue.id === venueSelection.selectedVenueId,
              )?.name ?? "Выберите ресторан"}
            </strong>
          </span>
          <b aria-hidden="true">Сменить ›</b>
        </Link>
      )}
      {venues.error && (
        <ErrorState error={venues.error} onRetry={venues.reload} compact />
      )}
      {resource.loading && <Loader />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {resource.data && (
        <>
          {(passProducts.data?.items.length ?? 0) > 0 && (
            <section className="subscription-storefront" id="subscriptions">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">Абонементы</p>
                  <h2>Выгодные наборы посещений</h2>
                </div>
              </div>
              <div className="horizontal-cards">
                {passProducts.data?.items.map((pass) => (
                  <article className="subscription-product" key={pass.id}>
                    {pass.image_url && (
                      <img
                        className="subscription-product__image"
                        src={pass.image_url}
                        alt=""
                      />
                    )}
                    <div className="subscription-product__body">
                      <Badge tone="accent">{pass.validity_days} дней</Badge>
                      <h3>{pass.name}</h3>
                      <p>{pass.description}</p>
                      <div className="subscription-product__purchase">
                        <div>
                          <strong>{formatMoney(pass.price_minor)}</strong>
                          <small>{pass.total_uses} использований</small>
                        </div>
                        <Button
                          onClick={() => {
                            setPassPurchase(null);
                            setPurchaseError(null);
                            setBuyingPass(pass);
                          }}
                        >
                          Купить
                        </Button>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}
          <div
            className="menu-category-row"
            role="group"
            aria-label="Категории меню"
          >
            <button
              className={`menu-category ${!category ? "is-active" : ""}`}
              onClick={() => setCategory("")}
              aria-pressed={!category}
            >
              <span
                className="menu-category__icon menu-category__icon--all"
                aria-hidden="true"
              >
                ☕
              </span>
              <span>Всё</span>
            </button>
            {resource.data.categories
              .filter((item) => item.visible)
              .map((item) => (
                <button
                  key={item.id}
                  className={`menu-category ${category === item.id ? "is-active" : ""}`}
                  onClick={() => setCategory(item.id)}
                  aria-pressed={category === item.id}
                >
                  {item.icon_url ? (
                    <img
                      className="menu-category__icon"
                      src={item.icon_url}
                      alt=""
                    />
                  ) : (
                    <span className="menu-category__icon" aria-hidden="true">
                      {item.name.trim().charAt(0).toLocaleUpperCase()}
                    </span>
                  )}
                  <span>{item.name}</span>
                </button>
              ))}
          </div>
          {visibleItems.length ? (
            <div className="menu-grid">
              {visibleItems.map((item) => (
                <article className="menu-card" key={item.id}>
                  <div className="menu-card__image">
                    {item.image_url ? (
                      <img src={item.image_url} alt="" />
                    ) : (
                      <span aria-hidden="true">☕</span>
                    )}
                  </div>
                  <div className="menu-card__body">
                    <div className="menu-card__title">
                      <h2>{item.name}</h2>
                      <span className="menu-card__price">
                        {item.old_price_minor != null &&
                          item.old_price_minor > item.price_minor && (
                            <del>{formatMoney(item.old_price_minor)}</del>
                          )}
                        <strong>{formatMoney(item.price_minor)}</strong>
                      </span>
                    </div>
                    <p>{item.description}</p>
                    <div className="tag-row">
                      {item.volume && <Badge>{item.volume}</Badge>}
                      {item.labels?.map((label) => (
                        <Badge key={label} tone="accent">
                          {label}
                        </Badge>
                      ))}
                    </div>
                    <Button onClick={() => startConfiguration(item)}>
                      В корзину
                    </Button>
                    {benefits.data?.enabled &&
                      (benefits.data.all_items ||
                      benefits.data.item_ids.includes(item.id) ? (
                        <Button
                          variant="secondary"
                          disabled={
                            benefits.data.balance_points <
                            Math.ceil(item.price_minor / 100)
                          }
                          onClick={() => {
                            setBenefitMode(true);
                            setSelectedModifiers({});
                            setConfigurationError(null);
                            setPurchaseKey(createIdempotencyKey());
                            setConfiguring(item);
                          }}
                        >
                          {benefits.data.balance_points === 0
                            ? "Лимит бонусов исчерпан"
                            : benefits.data.balance_points <
                                Math.ceil(item.price_minor / 100)
                              ? "Недостаточно бонусов сотрудника"
                              : "За бонусы сотрудника"}
                        </Button>
                      ) : (
                        <small className="muted">
                          Позиция вне программы сотрудников
                        </small>
                      ))}
                    {!guest && item.points_price && (
                      <Button
                        className="menu-card__points-button"
                        variant="secondary"
                        onClick={() => {
                          setPurchaseError(null);
                          setBuying(item);
                          setPurchaseKey(createIdempotencyKey());
                        }}
                      >
                        Купить за {item.points_price} баллов
                      </Button>
                    )}
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <EmptyState
              title="Ничего не найдено"
              text="В этой категории сейчас нет доступных позиций."
            />
          )}
          <p className="muted centered">
            Итоговая цена, модификаторы и скидки проверяются сервером при
            оформлении.
          </p>
          {guest && cart.count > 0 && (
            <Link
              className="button button--primary order-wide-action"
              to="/cart"
            >
              Корзина · {cart.count}
            </Link>
          )}
          {!guest && cart.count > 0 && (
            <Link
              className="button button--primary order-wide-action"
              to="/cart"
            >
              Корзина · {cart.count}
            </Link>
          )}
        </>
      )}
      {configuring && (
        <div className="purchase-sheet-backdrop">
          <Panel className="purchase-sheet" role="dialog" aria-modal="true">
            <h2>{configuring.name}</h2>
            {(configuring.modifier_groups ?? []).map((group) => {
              const volumeGroup = group.name.startsWith("Объём");
              const selectedOption = group.options.find(
                (option) => (selectedModifiers[option.id] ?? 0) > 0,
              );
              return (
                <fieldset className="modifier-choice" key={group.id}>
                  <legend>
                    {group.name} ·{" "}
                    {group.required ? "обязательно" : "по желанию"}
                  </legend>
                  {volumeGroup ? (
                    <select
                      aria-label={group.name}
                      value={selectedOption?.id ?? ""}
                      onChange={(event) => {
                        setConfigurationError(null);
                        setSelectedModifiers((current) => {
                          const next = { ...current };
                          group.options.forEach(
                            (option) => delete next[option.id],
                          );
                          if (event.target.value) next[event.target.value] = 1;
                          return next;
                        });
                      }}
                    >
                      <option value="">Выберите объём</option>
                      {group.options.map((option) => (
                        <option key={option.id} value={option.id}>
                          {option.name} —{" "}
                          {formatMoney(
                            configuring.price_minor + option.price_delta_minor,
                          )}
                        </option>
                      ))}
                    </select>
                  ) : (
                    group.options.map((option) => {
                      const single = group.max_selections === 1;
                      const checked = (selectedModifiers[option.id] ?? 0) > 0;
                      return (
                        <label key={option.id}>
                          <input
                            type={single ? "radio" : "checkbox"}
                            name={group.id}
                            checked={checked}
                            onChange={() => {
                              setConfigurationError(null);
                              setSelectedModifiers((current) => {
                                const next = { ...current };
                                if (single) {
                                  group.options.forEach(
                                    (value) => delete next[value.id],
                                  );
                                  next[option.id] = 1;
                                } else if (checked) delete next[option.id];
                                else next[option.id] = 1;
                                return next;
                              });
                            }}
                          />
                          <span>{option.name}</span>
                          <strong>
                            {option.price_delta_minor > 0
                              ? `+${formatMoney(option.price_delta_minor)}`
                              : "без доплаты"}
                          </strong>
                        </label>
                      );
                    })
                  )}
                </fieldset>
              );
            })}
            {configurationError && (
              <div className="inline-error">{configurationError}</div>
            )}
            <div className="action-row">
              <Button
                variant="secondary"
                disabled={purchasing}
                onClick={() => setConfiguring(null)}
              >
                Отмена
              </Button>
              <Button
                disabled={purchasing}
                onClick={() => void addConfiguredItem()}
              >
                {purchasing
                  ? "Покупаем…"
                  : benefitMode
                    ? `Купить за ${Math.ceil((configuring.price_minor + (configuring.modifier_groups ?? []).flatMap((group) => group.options).reduce((sum, option) => sum + option.price_delta_minor * (selectedModifiers[option.id] ?? 0), 0)) / 100)} бонусов сотрудника`
                    : "Добавить"}
              </Button>
            </div>
          </Panel>
        </div>
      )}
      {(buying || purchase) && (
        <div
          className="purchase-sheet-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closePurchaseFlow();
          }}
        >
          {buying ? (
            <Panel
              className="purchase-sheet"
              role="dialog"
              aria-modal="true"
              aria-labelledby="points-purchase-title"
            >
              <h2 id="points-purchase-title">Подтвердите покупку</h2>
              <p>
                {buying.name} за <strong>{buying.points_price} баллов</strong>.
                Баллы спишутся сразу, а вы получите QR-код награды.
              </p>
              {purchaseError && (
                <div className="inline-error">{purchaseError}</div>
              )}
              <div className="action-row">
                <Button
                  variant="secondary"
                  onClick={closePurchaseFlow}
                  disabled={purchasing}
                >
                  Отмена
                </Button>
                <Button
                  onClick={() => void confirmPointsPurchase()}
                  disabled={purchasing}
                  autoFocus
                >
                  {purchasing ? "Покупаем…" : "Списать баллы"}
                </Button>
              </div>
            </Panel>
          ) : (
            purchase && (
              <Panel
                className="purchase-sheet purchase-sheet--success"
                role="dialog"
                aria-modal="true"
                aria-labelledby="points-purchase-success-title"
              >
                <Badge tone="success">Награда готова</Badge>
                <h2 id="points-purchase-success-title">{purchase.item_name}</h2>
                <p>
                  Списано {purchase.points_spent}{" "}
                  {benefitMode ? "бонусов сотрудника" : "баллов"}. Осталось:{" "}
                  {purchase.balance_after}.
                </p>
                <div className="qr-frame">
                  <QRCodeSVG
                    value={purchase.qr_payload}
                    size={190}
                    level="M"
                    marginSize={2}
                    title="QR-код награды"
                  />
                </div>
                <small>Покажите этот QR-код бариста.</small>
                <Button
                  variant="secondary"
                  onClick={closePurchaseFlow}
                  autoFocus
                >
                  Закрыть
                </Button>
              </Panel>
            )
          )}
        </div>
      )}
      {(buyingPass || passPurchase) && (
        <div className="purchase-sheet-backdrop">
          <Panel className="purchase-sheet" role="dialog" aria-modal="true">
            {buyingPass ? (
              <>
                {buyingPass.image_url && (
                  <img
                    className="subscription-product__image"
                    src={buyingPass.image_url}
                    alt=""
                  />
                )}
                <h2>{buyingPass.name}</h2>
                <p>
                  {buyingPass.total_uses} использований в течение{" "}
                  {buyingPass.validity_days} дней.
                </p>
                <strong>{formatMoney(buyingPass.price_minor)}</strong>
                <Field label="Оплата на точке">
                  <select
                    value={passPayment}
                    onChange={(event) =>
                      setPassPayment(
                        event.target.value as "cash" | "card_on_receipt",
                      )
                    }
                  >
                    <option value="card_on_receipt">Картой</option>
                    <option value="cash">Наличными</option>
                  </select>
                </Field>
                {purchaseError && (
                  <div className="inline-error">{purchaseError}</div>
                )}
                <div className="action-row">
                  <Button
                    variant="secondary"
                    onClick={() => setBuyingPass(null)}
                  >
                    Отмена
                  </Button>
                  <Button
                    disabled={purchasing}
                    onClick={() => void confirmPassPurchase()}
                  >
                    {purchasing ? "Оформляем…" : "Оформить"}
                  </Button>
                </div>
              </>
            ) : (
              passPurchase && (
                <>
                  <Badge tone="success">Заказ оформлен</Badge>
                  <h2>Номер {passPurchase.number}</h2>
                  <p>
                    Оплатите {formatMoney(passPurchase.price_minor)} на точке.
                    После подтверждения сотрудником абонемент появится в
                    наградах со счётчиком и таймером.
                  </p>
                  <Button onClick={() => setPassPurchase(null)}>Понятно</Button>
                </>
              )
            )}
          </Panel>
        </div>
      )}
    </Page>
  );
}

export function PostPurchasePage() {
  const { operationId = "" } = useParams();
  const resource = useResource(
    () => coffeeApi.getPostPurchase(operationId),
    [operationId],
  );
  return (
    <Page title="Спасибо за визит" eyebrow="Как всё прошло">
      {resource.loading && <Loader />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {resource.data && (
        <>
          <div className="more-shortcuts" aria-label="Разделы">
            <Link className="more-shortcut" to="/reviews">
              <span aria-hidden="true">★</span>
              <span>
                <strong>Отзывы</strong>
                <small>Оценить визит и посмотреть отзывы</small>
              </span>
              <b aria-hidden="true">›</b>
            </Link>
            <Link className="more-shortcut" to="/profile">
              <span aria-hidden="true">○</span>
              <span>
                <strong>Профиль</strong>
                <small>Дата рождения и способы связи</small>
              </span>
              <b aria-hidden="true">›</b>
            </Link>
          </div>
          <Panel>
            <div className="profile-heading">
              <Avatar
                name={resource.data.barista_name}
                src={resource.data.photo_url}
                size="large"
              />
              <div>
                <Badge tone="accent">Ваш бариста</Badge>
                <h2>{resource.data.barista_name}</h2>
                <p>{resource.data.position}</p>
              </div>
            </div>
            {resource.data.tip_url && (
              <a
                className="button button--primary"
                href={resource.data.tip_url}
                target="_blank"
                rel="noreferrer"
              >
                Оставить чаевые
              </a>
            )}
            {resource.data.tip_qr_url && (
              <img
                className="qr-frame"
                src={resource.data.tip_qr_url}
                alt="QR для чаевых"
              />
            )}
          </Panel>
        </>
      )}
    </Page>
  );
}

export function MorePage() {
  const resource = useResource(coffeeApi.getMore);
  const [rating, setRating] = useState(5);
  const [category, setCategory] = useState("other");
  const [message, setMessage] = useState("");
  const [mayContact, setMayContact] = useState(true);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const sendFeedback = async (event: FormEvent) => {
    event.preventDefault();
    if (message.trim().length < 3) {
      setFormError("Напишите хотя бы несколько слов");
      return;
    }
    setSending(true);
    setFormError(null);
    try {
      await coffeeApi.submitFeedback({
        rating,
        category,
        message: message.trim(),
        may_contact: mayContact,
      });
      setSent(true);
      setMessage("");
    } catch (reason) {
      setFormError(
        reason instanceof Error
          ? reason.message
          : "Не удалось отправить сообщение",
      );
    } finally {
      setSending(false);
    }
  };

  return (
    <Page title="Ещё" eyebrow="Всё о кофейне">
      <Install />
      <Diagnostics />
      {resource.loading && <Loader />}
      {resource.error && (
        <ErrorState error={resource.error} onRetry={resource.reload} />
      )}
      {resource.data && (
        <>
          <Panel>
            <h2>{resource.data.contacts.coffee_shop_name}</h2>
            <p>{resource.data.contacts.description}</p>
            {resource.data.contacts.locations.map((location) => (
              <div className="location" key={location.id}>
                <strong>{location.address}</strong>
                <span>{location.hours}</span>
                <div className="action-row">
                  {location.map_url && (
                    <a
                      className="button button--secondary"
                      href={location.map_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      На карте
                    </a>
                  )}
                  {location.phone && (
                    <a
                      className="button button--ghost"
                      href={`tel:${location.phone}`}
                    >
                      Позвонить
                    </a>
                  )}
                </div>
              </div>
            ))}
          </Panel>
          <section>
            <div className="section-heading">
              <h2>Наша команда</h2>
            </div>
            <div className="card-list">
              {resource.data.staff.map((staff) => (
                <Panel className="staff-public-card" key={staff.id}>
                  <Avatar
                    name={staff.display_name}
                    src={staff.photo_url}
                    size="large"
                  />
                  <div>
                    <h3>{staff.display_name}</h3>
                    <p className="muted">{staff.position}</p>
                    <p>{staff.bio}</p>
                    {staff.tip_url && (
                      <a
                        className="text-link"
                        href={staff.tip_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Оставить чаевые ↗
                      </a>
                    )}
                    {staff.tip_qr_url && (
                      <img
                        className="qr-frame"
                        src={staff.tip_qr_url}
                        alt="QR для чаевых"
                      />
                    )}
                    <small>Перевод проходит через сторонний сервис.</small>
                  </div>
                </Panel>
              ))}
            </div>
          </section>
          <Panel>
            <h2>Обратная связь</h2>
            {sent && (
              <div className="inline-success" role="status">
                Спасибо! Обращение отправлено.
              </div>
            )}
            <form
              className="form"
              onSubmit={(event) => void sendFeedback(event)}
            >
              <Field label="Оценка">
                <div className="rating" role="radiogroup" aria-label="Оценка">
                  {[1, 2, 3, 4, 5].map((value) => (
                    <button
                      type="button"
                      key={value}
                      className={value <= rating ? "is-active" : ""}
                      onClick={() => setRating(value)}
                      aria-label={`${value} из 5`}
                    >
                      ★
                    </button>
                  ))}
                </div>
              </Field>
              <Field label="Категория">
                <select
                  value={category}
                  onChange={(event) => setCategory(event.target.value)}
                >
                  <option value="food_and_drinks">Напитки и еда</option>
                  <option value="application">Приложение</option>
                  <option value="loyalty">Программа лояльности</option>
                  <option value="other">Другое</option>
                </select>
              </Field>
              <Field label="Сообщение" error={formError ?? undefined}>
                <textarea
                  rows={4}
                  value={message}
                  onChange={(event) => setMessage(event.target.value)}
                  maxLength={1000}
                  placeholder="Расскажите, что понравилось или что можно улучшить"
                />
              </Field>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={mayContact}
                  onChange={(event) => setMayContact(event.target.checked)}
                />
                <span>Можно связаться со мной по этому обращению</span>
              </label>
              <Button type="submit" disabled={sending}>
                {sending ? "Отправляем…" : "Отправить"}
              </Button>
            </form>
          </Panel>
          <Panel>
            <h2>Правила и приватность</h2>
            <details>
              <summary>Как работает программа</summary>
              <p>
                Баллы, посещения и штампы начисляет сотрудник после
                подтверждения покупки. Условия наград отображаются в разделе
                «Награды».
              </p>
            </details>
            <details>
              <summary>Политика конфиденциальности</summary>
              <p>{resource.data.contacts.privacy_policy}</p>
            </details>
            {resource.data.contacts.support_contact && (
              <p>
                Поддержка:{" "}
                <strong>{resource.data.contacts.support_contact}</strong>
              </p>
            )}
          </Panel>
        </>
      )}
    </Page>
  );
}
