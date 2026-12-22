import { useEffect, useState, type FormEvent } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { coffeeApi, ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { brand, telegramBotUsername } from "../config";
import { useResource } from "../hooks/useResource";
import { Install } from "../install";
import { MenuPage } from "../pages/customer";
import { formatMoney } from "../utils/format";
import { useCart } from "./CartContext";
import { TelegramLogin } from "./TelegramLogin";
import { ErrorState } from "./ui";
import "./guest.css";

function CodeForm({ back }: { back: () => void }) {
  const auth = useAuth();
  const [value, setValue] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [seconds, setSeconds] = useState(0);
  const [widget, showWidget] = useState(false);
  useEffect(() => {
    if (!seconds) return;
    const timer = setTimeout(() => setSeconds(seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [seconds]);
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      if (sent) {
        if (!auth.loginWithCode) throw new Error();
        await auth.loginWithCode(code);
      } else {
        await coffeeApi.requestCode(value.trim());
        setSent(true);
        setSeconds(60);
        setCode("");
      }
    } catch (e) {
      setError(
        e instanceof ApiError &&
          [
            "otp_invalid",
            "otp_limit",
            "otp_unavailable",
            "invalid_phone",
          ].includes(e.code)
          ? e.message
          : sent
            ? "Не удалось войти. Проверьте код и соединение."
            : "Проверьте username или телефон и подключение к сети.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel guest-form">
      <button className="text-link" onClick={back}>
        ← Вернуться
      </button>
      <h1>{sent ? "Введите код" : "Вход через бота"}</h1>
      <p>
        {sent
          ? "Если профиль найден, бот пришлёт 6 цифр в Telegram. Код действует 5 минут."
          : "Укажите имя пользователя в Telegram или телефон, уже привязанный к вашему профилю."}
      </p>
      <form onSubmit={submit}>
        {sent ? (
          <label>
            Код из Telegram
            <input
              key="code"
              autoComplete="one-time-code"
              inputMode="numeric"
              pattern="[0-9]{6}"
              required
              maxLength={6}
              placeholder="000000"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/[^0-9]/g, ""))}
            />
          </label>
        ) : (
          <label>
            Username или телефон
            <input
              key="identifier"
              autoComplete="username"
              required
              maxLength={64}
              placeholder="@username или +7 900 000-00-00"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
          </label>
        )}
        {error && <p role="alert">{error}</p>}
        <button
          disabled={busy || (!sent && seconds > 0)}
          className="button button--primary"
        >
          {busy
            ? "Проверяем…"
            : sent
              ? "Подтвердить код"
              : seconds
                ? "Повторить через " + seconds + " с"
                : "Получить код"}
        </button>
      </form>
      {sent && (
        <button
          className="text-link"
          disabled={busy}
          onClick={() => {
            setSent(false);
            setError("");
            setCode("");
          }}
        >
          Изменить данные или запросить заново
        </button>
      )}
      <p>
        Нет сообщения? Откройте бота и нажмите «Старт». Для входа по номеру
        поделитесь своим контактом в боте.
      </p>
      {telegramBotUsername && (
        <a
          href={"https://t.me/" + telegramBotUsername}
          target="_blank"
          rel="noreferrer"
        >
          Открыть бота ↗
        </a>
      )}
      <button className="text-link" onClick={() => showWidget(!widget)}>
        Другой способ входа
      </button>
      {widget && <TelegramLogin onLogin={auth.loginWithTelegram} />}
    </section>
  );
}

function Basket({ checkout }: { checkout: () => void }) {
  const cart = useCart();
  return (
    <section className="panel guest-basket">
      <h1>Корзина</h1>
      {!cart.count ? (
        <>
          <p>Здесь появятся выбранные блюда и напитки.</p>
          <Link className="button button--primary" to="/menu">
            Выбрать в меню
          </Link>
        </>
      ) : (
        <>
          {cart.items.map((i) => (
            <article key={i.line_id}>
              {i.image_url && <img alt="" src={i.image_url} />}
              <div>
                <strong>{i.name}</strong>
                <p>{i.modifier_names.join(" · ")}</p>
                <div className="guest-controls">
                  <button
                    aria-label={"Уменьшить " + i.name}
                    disabled={i.quantity === 1}
                    onClick={() => cart.setQuantity(i.line_id, i.quantity - 1)}
                  >
                    −
                  </button>
                  {i.quantity}
                  <button
                    aria-label={"Добавить " + i.name}
                    disabled={i.quantity >= 99}
                    onClick={() => cart.setQuantity(i.line_id, i.quantity + 1)}
                  >
                    +
                  </button>
                  <button onClick={() => cart.remove(i.line_id)}>Убрать</button>
                </div>
              </div>
              <b>{formatMoney(i.quantity * i.unit_estimate_minor)}</b>
            </article>
          ))}
          <h2>
            Предварительно ·{" "}
            {formatMoney(
              cart.items.reduce(
                (v, i) => v + i.unit_estimate_minor * i.quantity,
                0,
              ),
            )}
          </h2>
          <button className="button button--primary" onClick={checkout}>
            Оформить заказ
          </button>
        </>
      )}
    </section>
  );
}

export function PublicShop({ checking }: { checking: boolean }) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const cart = useCart();
  const [login, show] = useState(false);
  const info = useResource(coffeeApi.getContacts);
  const offers = useResource(coffeeApi.promotions);
  const profile = pathname === "/profile";
  const menu = ["/", "/menu", "/restaurants"].includes(pathname);
  const cartOpen = pathname === "/cart";
  const locked = !profile && !menu && !cartOpen;
  useEffect(() => {
    show(false);
    window.scrollTo?.(0, 0);
  }, [pathname]);
  return (
    <main className="guest-shell">
      <header>
        <Link to="/">{info.data?.coffee_shop_name || brand.name}</Link>
        <Link to="/profile">Гость</Link>
      </header>
      {login ? (
        <CodeForm back={() => show(false)} />
      ) : (
        <>
          {!cartOpen && (
            <section className="guest-invite">
              <small>
                {profile
                  ? "ГОСТЕВОЙ ПРОФИЛЬ"
                  : locked
                    ? "ЛИЧНЫЙ КАБИНЕТ"
                    : "ПРОГРАММА ЛОЯЛЬНОСТИ"}
              </small>
              <h1>
                {profile
                  ? "Вы в гостях"
                  : locked
                    ? pathname === "/checkout"
                      ? "Войдите для заказа"
                      : "Войдите в профиль"
                    : "Кофе с бонусами"}
              </h1>
              <p>
                {locked
                  ? "Ваше заведение и корзина сохранятся. После входа вы сможете продолжить."
                  : "Войдите, чтобы копить баллы, получать награды и видеть свои покупки."}
              </p>
              <button
                disabled={checking}
                className="button"
                onClick={() => show(true)}
              >
                Войти через Telegram
              </button>
              {locked && <Link to="/menu">Вернуться в меню</Link>}
            </section>
          )}
          {profile && (
            <section className="panel guest-profile">
              {[
                ["/card", "Мой QR"],
                ["/history", "История покупок"],
                ["/rewards", "Награды"],
                ["/orders", "Мои заказы"],
              ].map(([to, label]) => (
                <Link key={to} to={to ?? "/"}>
                  {label} <span>›</span>
                </Link>
              ))}
              <Install />
            </section>
          )}
          {cartOpen && <Basket checkout={() => navigate("/checkout")} />}
          {(profile || menu) && (
            <div className="guest-info">
              <details>
                <summary>Адреса и часы работы</summary>
                {info.data?.locations.map((l) => (
                  <p key={l.id}>
                    <strong>{l.name}</strong> · {l.address}
                    <br />
                    {l.hours} {l.phone}
                  </p>
                ))}
                {info.data?.support_contact}
                {info.error && (
                  <ErrorState error={info.error} onRetry={info.reload} />
                )}
              </details>
              <details>
                <summary>Акции</summary>
                {offers.data?.items.map((o) => (
                  <p key={o.id}>
                    <strong>{o.title}</strong>
                    <br />
                    {o.text}
                  </p>
                ))}
                {offers.data && !offers.data.items.length && (
                  <p>Пока нет активных акций</p>
                )}
                {offers.error && (
                  <ErrorState error={offers.error} onRetry={offers.reload} />
                )}
              </details>
            </div>
          )}
          {menu && <MenuPage guest />}
        </>
      )}
      <nav aria-label="Гостевое меню">
        {[
          ["/", "Меню"],
          ["/cart", "Корзина" + (cart.count ? " · " + cart.count : "")],
          ["/profile", "Профиль"],
        ].map(([to, label]) => (
          <NavLink key={to} to={to ?? "/"} onClick={() => show(false)}>
            {label}
          </NavLink>
        ))}
      </nav>
    </main>
  );
}
