import { OperationRecovery } from "./OperationRecovery";
import {
  NavLink,
  Navigate,
  Outlet,
  useLocation,
  useNavigate,
} from "react-router-dom";
import { Fragment, useState, type ReactNode } from "react";
import type { Role } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { brand } from "../config";
import { appThemes, applyTheme, readTheme, type AppTheme } from "../theme";
import { Avatar, Button, ErrorState, Loader } from "./ui";
import { TelegramLogin } from "./TelegramLogin";
import { useOptionalCart } from "./CartContext";

const roleLabels: Record<Role, string> = {
  customer: "Гость",
  staff: "Сотрудник",
  courier: "Курьер",
  admin: "Администратор",
  owner: "Владелец",
};

const roleHome: Record<Role, string> = {
  customer: "/",
  staff: "/staff",
  courier: "/courier",
  admin: "/admin",
  owner: "/admin",
};

const navItems: Record<
  "customer" | "staff" | "courier" | "admin",
  Array<{
    to: string;
    label: string;
    icon: string;
    end?: boolean;
    section?: string;
  }>
> = {
  customer: [
    { to: "/", label: "Главная", icon: "⌂", end: true },
    { to: "/restaurants", label: "Рестораны", icon: "⌖" },
    { to: "/menu", label: "Меню", icon: "☕" },
    { to: "/cart", label: "Корзина", icon: "▣" },
    { to: "/card", label: "Мой QR", icon: "▦" },
    { to: "/rewards", label: "Награды", icon: "◇" },
    { to: "/history", label: "История", icon: "↻" },
    { to: "/orders", label: "Мои заказы", icon: "◫" },
    { to: "/profile", label: "Профиль", icon: "○" },
    { to: "/more", label: "О кофейне", icon: "⌂" },
  ],
  staff: [
    { to: "/staff", label: "Работа", icon: "▦", end: true },
    { to: "/staff/scan", label: "Сканер", icon: "◎" },
    { to: "/staff/recent", label: "Операции", icon: "↻" },
    { to: "/staff/orders", label: "Заказы", icon: "▣" },
    { to: "/staff/receipts", label: "Чеки", icon: "▤" },
    { to: "/staff/profile", label: "Профиль", icon: "○" },
  ],
  courier: [
    { to: "/courier", label: "Доступные", icon: "▣", end: true },
    { to: "/courier/mine", label: "Мои", icon: "◇" },
  ],
  admin: [
    { to: "/admin", label: "Обзор", icon: "⌂", end: true, section: "Работа" },
    { to: "/staff/orders", label: "Заказы", icon: "▣" },
    { to: "/staff/receipts", label: "Чеки", icon: "▤" },
    {
      to: "/admin/users",
      label: "Клиенты",
      icon: "○",
      section: "Команда и гости",
    },
    { to: "/admin/staff", label: "Сотрудники", icon: "◇" },
    { to: "/admin/feedback", label: "Обращения", icon: "✉" },
    { to: "/admin/reviews", label: "Отзывы", icon: "★" },
    {
      to: "/admin/venues",
      label: "Заведения и точки",
      icon: "⌖",
      section: "Витрина",
    },
    { to: "/admin/menu", label: "Меню", icon: "☕" },
    { to: "/admin/promotions", label: "Акции", icon: "%" },
    { to: "/admin/subscriptions", label: "Абонементы", icon: "◇" },
    { to: "/admin/pricing", label: "Цены", icon: "₽" },
    {
      to: "/admin/settings",
      label: "Лояльность",
      icon: "⚙",
      section: "Настройки",
    },
    { to: "/admin/bulk-bonus", label: "Бонусы", icon: "+" },
    { to: "/admin/delivery", label: "Доставка", icon: "▣" },
    { to: "/admin/events", label: "События", icon: "↻" },
    { to: "/admin/analytics", label: "Аналитика", icon: "⌁" },
    { to: "/admin/help", label: "Помощь", icon: "?" },
  ],
};

function effectiveNavRole(
  role: Role,
): "customer" | "staff" | "courier" | "admin" {
  if (role === "owner" || role === "admin") return "admin";
  return role;
}

import { MenuPage } from "../pages/customer";
import { coffeeApi } from "../api/client";
import { useResource } from "../hooks/useResource";
import { getTelegramInitData } from "../telegram";
import { Install } from "../install";
function PublicShop() {
  const auth = useAuth();
  const [login, show] = useState(false);
  const info = useResource(coffeeApi.getContacts);
  const offers = useResource(coffeeApi.promotions);
  return (
    <main style={{ maxWidth: 720, margin: "auto", padding: "18px 16px 100px" }}>
      <h1>{info.data?.coffee_shop_name ?? "Меню"}</h1>
      <p>
        Выбирайте товары без регистрации. Для заказа, начисления и списания
        баллов войдите в свой профиль.
      </p>
      <button
        id="signin"
        className="button button--primary"
        onClick={() => show(!login)}
      >
        Войти через Telegram
      </button>
      {login && <TelegramLogin onLogin={auth.loginWithTelegram} />}
      <Install />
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
        {info.error && <ErrorState error={info.error} onRetry={info.reload} />}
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
        {offers.error && (
          <ErrorState error={offers.error} onRetry={offers.reload} />
        )}
      </details>
      <MenuPage guest />
    </main>
  );
}
function SessionButtons() {
  const auth = useAuth();
  const [status, set] = useState("");
  if (auth.isDemo || getTelegramInitData()) return null;
  return (
    <>
      <button
        className="button"
        onClick={() =>
          void auth
            .logout()
            .catch(() => set("Выход не выполнен. Проверьте соединение."))
        }
      >
        Выйти
      </button>
      <button
        className="button"
        onClick={() =>
          void coffeeApi
            .logoutOthers()
            .then(() => set("Другие сеансы завершены"))
            .catch(() => set("Не удалось завершить сеансы"))
        }
      >
        Выйти на других устройствах
      </button>
      <span role="status">{status}</span>
    </>
  );
}
export function AuthGate() {
  const auth = useAuth();
  if (auth.loading)
    return (
      <div className="bootstrap">
        <Loader label="Проверяем вход…" />
      </div>
    );
  if (
    auth.error &&
    !getTelegramInitData() &&
    !location.pathname.startsWith("/admin")
  )
    return <PublicShop />;
  if (auth.error)
    return (
      <div className="bootstrap">
        <div className="state state--card browser-login">
          <span className="state__icon">TG</span>
          <h1>Вход через Telegram</h1>
          <p>
            Откройте Mini App внутри Telegram или войдите здесь через защищённый
            Telegram Login.
          </p>
          <PasswordLoginForm />
          <div className="login-divider">
            <span>или</span>
          </div>
          <TelegramLogin onLogin={auth.loginWithTelegram} />
          <button className="text-link" type="button" onClick={auth.retry}>
            Повторить вход через Mini App
          </button>
        </div>
      </div>
    );
  if (!auth.actor)
    return (
      <div className="bootstrap">
        <ErrorState
          error={new Error("Сессия не найдена")}
          onRetry={auth.retry}
        />
      </div>
    );
  return <AppShell />;
}

function PasswordLoginForm() {
  const auth = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  return (
    <form
      className="password-login"
      onSubmit={(event) => {
        event.preventDefault();
        setError("");
        void auth
          .loginWithPassword({ username, password })
          .catch(() => setError("Проверьте логин и пароль"));
      }}
    >
      <label>
        <span>Логин администратора</span>
        <input
          autoComplete="username"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          required
        />
      </label>
      <label>
        <span>Пароль</span>
        <input
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
          minLength={8}
        />
      </label>
      {error && <p className="field__error">{error}</p>}
      <Button type="submit">Войти</Button>
    </form>
  );
}

function AppShell() {
  const { actor, activeRole, availableRoles, setActiveRole, isDemo } =
    useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const cart = useOptionalCart();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [theme, setTheme] = useState<AppTheme>(readTheme);
  const navRole = effectiveNavRole(activeRole);
  const changeRole = (value: Role) => {
    setActiveRole(value);
    navigate(roleHome[value]);
  };
  const cycleTheme = () => {
    const currentIndex = appThemes.findIndex((item) => item.id === theme);
    const next =
      appThemes[(currentIndex + 1) % appThemes.length] ?? appThemes[0];
    if (!next) return;
    setTheme(next.id);
    applyTheme(next.id);
  };
  const currentTheme =
    appThemes.find((item) => item.id === theme) ?? appThemes[0];

  return (
    <div className={`app-shell app-shell--${navRole}`}>
      <header className="topbar">
        <button
          className="menu-toggle"
          type="button"
          aria-label="Открыть меню"
          aria-expanded={drawerOpen}
          onClick={() => setDrawerOpen(true)}
        >
          <span aria-hidden="true">☰</span>
        </button>
        <button
          className="brand"
          onClick={() => navigate(roleHome[activeRole])}
          aria-label={`${brand.name}: на главную`}
        >
          {actor?.photo_url ? (
            <Avatar
              name={actor.display_name}
              src={actor.photo_url}
              size="small"
            />
          ) : (
            <span className="brand__mark">{brand.shortName}</span>
          )}
          <span>
            <strong>{brand.name}</strong>
            <small>{brand.greeting}</small>
          </span>
        </button>
        <div className="topbar-controls">
          <button
            className="theme-cycle"
            type="button"
            onClick={cycleTheme}
            aria-label={`Тема: ${currentTheme?.label}. Переключить тему`}
            title={`Тема: ${currentTheme?.label}`}
          >
            {currentTheme?.icon}
          </button>
          <label className="role-picker">
            <span className="sr-only">Режим приложения</span>
            <select
              value={activeRole}
              onChange={(event) => changeRole(event.target.value as Role)}
              aria-label="Режим приложения"
            >
              {availableRoles.map((role) => (
                <option key={role} value={role}>
                  {roleLabels[role]}
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>
      {isDemo && (
        <div className="demo-banner" role="status">
          Демо-данные · API-пути готовы к подключению
        </div>
      )}
      <div className="content">
        {actor && !isDemo && (
          <OperationRecovery key={actor.id} actor={actor.id} />
        )}
        <Outlet />
      </div>
      {drawerOpen && (
        <button
          className="nav-drawer-backdrop"
          type="button"
          aria-label="Закрыть меню"
          onClick={() => setDrawerOpen(false)}
        />
      )}
      <aside className={`nav-drawer ${drawerOpen ? "is-open" : ""}`}>
        <div className="nav-drawer__header">
          <div>
            <small>{roleLabels[activeRole]}</small>
            <strong>{actor?.display_name}</strong>
          </div>
          <button
            type="button"
            onClick={() => setDrawerOpen(false)}
            aria-label="Закрыть меню"
          >
            ×
          </button>
        </div>
        <nav className="side-nav" aria-label="Основная навигация">
          {navItems[navRole].map((item) => (
            <Fragment key={item.to}>
              {item.section && (
                <span className="side-nav__section">{item.section}</span>
              )}
              <NavLink
                to={item.to}
                end={item.end}
                onClick={() => setDrawerOpen(false)}
                className={({ isActive }) =>
                  isActive ||
                  (!item.end && location.pathname.startsWith(item.to))
                    ? "side-nav__item is-active"
                    : "side-nav__item"
                }
              >
                <span aria-hidden="true">{item.icon}</span>
                <span>{item.label}</span>
                {item.to === "/cart" && (cart?.count ?? 0) > 0 && (
                  <b className="nav-badge">{cart?.count}</b>
                )}
              </NavLink>
            </Fragment>
          ))}
        </nav>
        <SessionButtons />
      </aside>
      {navRole === "customer" && (
        <nav className="bottom-nav" aria-label="Быстрая навигация">
          {[
            { to: "/", label: "Главная", icon: "⌂", end: true },
            { to: "/menu", label: "Меню", icon: "☕" },
            { to: "/card", label: "QR", icon: "▦" },
            { to: "/rewards", label: "Награды", icon: "◇" },
            { to: "/more", label: "Ещё", icon: "•••" },
          ].map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                isActive ? "bottom-nav__item is-active" : "bottom-nav__item"
              }
            >
              <span aria-hidden="true">{item.icon}</span>
              <small>{item.label}</small>
            </NavLink>
          ))}
        </nav>
      )}
      {navRole === "customer" && (cart?.count ?? 0) > 0 && (
        <NavLink
          className="floating-cart"
          to="/cart"
          aria-label={`Корзина: ${cart?.count} позиций`}
        >
          <span aria-hidden="true">▣</span>
          <b>{cart?.count}</b>
        </NavLink>
      )}
      <span className="sr-only">Пользователь: {actor?.display_name}</span>
    </div>
  );
}

export function RoleGuard({
  allow,
  children,
}: {
  allow: Role[];
  children: ReactNode;
}) {
  const { activeRole } = useAuth();
  if (!allow.includes(activeRole))
    return <Navigate to={roleHome[activeRole]} replace />;
  return <>{children}</>;
}

export function NotFoundPage() {
  const { activeRole } = useAuth();
  const navigate = useNavigate();
  return (
    <main className="bootstrap">
      <div className="state state--card">
        <span className="state__icon">404</span>
        <h1>Страница не найдена</h1>
        <p>Возможно, ссылка устарела.</p>
        <Button onClick={() => navigate(roleHome[activeRole])}>
          На главную
        </Button>
      </div>
    </main>
  );
}
