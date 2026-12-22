// Run only with disposable containers. No production config, mounts, worker or bot.
const { execFileSync } = require("node:child_process");
const { randomUUID } = require("node:crypto");
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const name = "cf-e2e-" + randomUUID().slice(0, 8),
  db = name + "-db",
  api = name + "-api",
  web = name + "-web";
const docker = (args, input) =>
  execFileSync("docker", args, {
    input,
    encoding: "utf8",
    stdio: ["pipe", "pipe", "pipe"],
  }).trim();
const sql = (q) =>
  docker([
    "exec",
    db,
    "psql",
    "-XAtq",
    "-v",
    "ON_ERROR_STOP=1",
    "-U",
    "postgres",
    "-c",
    q,
  ]);
const wait = async (f) => {
  for (let i = 0; i < 60; i++) {
    try {
      if (await f()) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 500));
  }
  throw Error("Readiness timeout");
};
const fixture = `from uuid import uuid4
import asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker,create_async_engine
from app.models.access import StaffMember
from app.models.enums import Role
from app.models.loyalty import LoyaltySettings
from app.repositories.identity import IdentityRepository
from app.security.telegram import TelegramUserData
from app.services.identity import IdentityService
from app.core.config import AppEnvironment, Settings
import os,json
async def run():
 e=create_async_engine(os.environ['DATABASE_URL'])
 sessions=async_sessionmaker(e,expire_on_commit=False)
 tokens=[]
 for i in [2,3]:
  async with sessions() as s:
   service=IdentityService(settings=Settings(app_env=AppEnvironment.DEVELOPMENT),repository=IdentityRepository(s))
   r=await service.register_telegram_user(TelegramUserData(id=1000000000000+i,first_name='Test'+str(i)))
   if i==2 and r.created:
    s.add(StaffMember(id=uuid4(),user_id=r.identity.user.id,role=Role.ADMIN,is_active=True,display_name='Lab2'))
    await s.commit()
  async with sessions() as s:
   auth=await IdentityService(settings=Settings(app_env=AppEnvironment.DEVELOPMENT,dev_auth_enabled=True,dev_auth_telegram_id=1000000000000+i),repository=IdentityRepository(s)).authenticate("")
   tokens.append(auth.access_token)
 async with sessions.begin() as s:
  config=(await s.scalars(select(LoyaltySettings))).one()
  config.large_operation_threshold_minor=25000
  config.large_operation_requires_approval=True
  from sqlalchemy import text
  row=(await s.execute(text('select u.id,l.id,l.venue_id,c.short_code from users u join user_cards c on c.user_id=u.id cross join locations l where u.telegram_id=1000000000003 and l.is_default'))).one()
  print(json.dumps(tokens+list(map(str,row))))
 await e.dispose()
asyncio.run(run())`;
async function main() {
  const backend = process.env.BACKEND_IMAGE || "coffie-bot-backend:local",
    frontend = process.env.FRONTEND_IMAGE || "coffie-bot-frontend:local";
  const env = [
    "--network",
    name,
    "-e",
    "APP_ENV=development",
    "-e",
    "DEV_AUTH_ENABLED=true",
    "-e",
    "DEV_AUTH_TELEGRAM_ID=1000000000001",
    "-e",
    "DATABASE_URL=postgresql+asyncpg://postgres@db:5432/postgres",
  ];
  docker(["network", "create", "--internal", name]);
  let browser;
  try {
    docker([
      "run",
      "--rm",
      "-d",
      "--name",
      db,
      "--network",
      name,
      "--network-alias",
      "db",
      "-e",
      "POSTGRES_HOST_AUTH_METHOD=trust",
      "postgres:17-alpine",
    ]);
    await wait(
      () =>
        sql("select 1") == "1" &&
        docker(["exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]),
    );
    docker(["run", "--rm", ...env, backend, "alembic", "upgrade", "head"]);
    docker([
      "run",
      "--rm",
      ...env,
      "-v",
      process.cwd() + "/configs/demo-seed.json:/app/configs/demo.json:ro",
      backend,
      "python",
      "-m",
      "app.cli",
      "seed",
      "--file",
      "/app/configs/demo.json",
    ]);
    sql("UPDATE staff_members SET role='owner'");
    // Exercise anonymous requests on a real API with development login off.
    // Playwright routing cannot reliably intercept requests controlled by a worker.
    docker([
      "run",
      "--rm",
      "-d",
      "--name",
      web,
      "-p",
      "127.0.0.1::80",
      frontend,
    ]);
    docker(["network", "connect", name, web]);
    const url = "http://" + docker(["port", web, "80/tcp"]);
    const path = url + "/api/v1/";
    const testToken = "123456789:" + randomUUID();
    const startApi = (dev) =>
      docker([
        "run",
        "--rm",
        "-d",
        "--name",
        api,
        ...env,
        "-e",
        "DEV_AUTH_ENABLED=" + dev,
        "-e",
        "CORS_ORIGINS=" + JSON.stringify([url]),
        ...(!dev ? ["-e", "BOT_TOKEN=" + testToken] : []),
        "--network-alias",
        "backend",
        backend,
      ]);
    startApi(!process.env.WEB_QA);
    const [staff, guest, uid, lid, vid, short] = JSON.parse(
      docker(["exec", "-i", api, "python", "-"], fixture).split("\n").at(-1),
    );
    await wait(async () => (await fetch(path + "health/live")).ok);
    browser = await chromium.launch({ channel: "chrome" });
    if (process.env.WEB_QA) {
      const engines = require("playwright-core");
      const fs = require("node:fs");
      const folder = process.env.WEB_QA;
      fs.mkdirSync(folder, { recursive: true });
      for (const type of ["chromium", "firefox", "webkit"]) {
        const engine =
          type === "chromium" ? browser : await engines[type].launch();
        try {
          const page = await engine.newPage({
            serviceWorkers: "allow",
            viewport: { width: 390, height: 844 },
          });
          page.setDefaultTimeout(9000);
          const external = [];
          page.on("pageerror", (e) =>
            console.log(type, e.name, e.message.slice(0, 100)),
          );
          await page.route("https://**/*", (r) => {
            external.push(r.request().url());
            return r.abort();
          });
          await page.goto(url);
          await page.getByText("В корзину", { exact: true }).first().waitFor();
          assert.equal(
            external.filter((u) => u.includes("telegram.org/js")).length,
            0,
          );
          assert.equal(
            await page.evaluate(
              () => document.documentElement.scrollWidth <= innerWidth,
            ),
            true,
          );
          await page.screenshot({
            path: folder + "/" + type + "-guest.png",
            fullPage: true,
          });
          await page.setViewportSize({ width: 1366, height: 840 });
          await page.screenshot({ path: folder + "/" + type + "-desktop.png" });
          await page.goto(url + "/admin");
          await page
            .getByText("Вход через Telegram", { exact: true })
            .waitFor()
            .catch(async (e) => {
              console.log(
                (await page.locator("body").innerText()).slice(0, 200),
              );
              throw e;
            });
          await page.screenshot({ path: folder + "/" + type + "-login.png" });
          await page.evaluate(async () => {
            await Promise.race([
              navigator.serviceWorker.ready,
              new Promise((_, reject) =>
                setTimeout(() => reject(new Error("worker not ready")), 9000),
              ),
            ]);
          });
          await page.reload();
          await page
            .getByText("Вход через Telegram", { exact: true })
            .waitFor();
          assert.equal(
            await page.evaluate(() => !!navigator.serviceWorker.controller),
            true,
          );
          if (type === "chromium") {
            await page.evaluate(() =>
              navigator.serviceWorker.ready.then(() => true),
            );
            await page.reload();
            // Exercise the real verifier and secure cookie on loopback. No Telegram traffic.
            const { createHash, createHmac } = require("node:crypto");
            async function signIn(id, first_name) {
              const data = {
                auth_date: Math.floor(Date.now() / 1000),
                first_name,
                id,
              };
              const body = Object.entries(data)
                .map(([k, v]) => k + "=" + v)
                .join("\n");
              const hash = createHmac(
                "sha256",
                createHash("sha256").update(testToken).digest(),
              )
                .update(body)
                .digest("hex");
              const result = await page.evaluate(
                async (payload) => {
                  const response = await fetch("/api/v1/auth/telegram/web", {
                    method: "POST",
                    headers: {
                      "Content-Type": "application/json",
                      "X-Coffie-Web": "1",
                    },
                    body: JSON.stringify(payload),
                  });
                  return [
                    response.status,
                    (await response.json()).access_token === "",
                  ];
                },
                { ...data, hash },
              );
              assert.deepEqual(result, [200, true]);
              await page.goto(url + "/profile");
              await page
                .locator(".profile-card h2")
                .filter({ hasText: first_name })
                .waitFor();
              assert.equal(
                await page.evaluate(
                  () =>
                    document.cookie.includes("__Host-coffie") ||
                    !!sessionStorage.getItem("coffie.session"),
                ),
                false,
              );
            }
            await signIn(1000000000003, "Test3");
            await page.reload();
            await page
              .locator(".profile-card h2")
              .filter({ hasText: "Test3" })
              .waitFor();
            const toggle = page.getByRole("button", {
              name: "Открыть меню",
              exact: true,
            });
            if (await toggle.isVisible()) await toggle.click();
            await page
              .getByRole("button", { name: "Выйти", exact: true })
              .click();
            await page
              .getByText("Войти через Telegram", { exact: true })
              .waitFor();
            assert.equal(
              (await page.context().cookies()).some(
                (c) => c.name === "__Host-coffie",
              ),
              false,
            );
            await signIn(1000000000004, "Test4");
            assert.equal(
              await page.getByText("Test3", { exact: true }).count(),
              0,
            );
            console.log("Cookie restore, logout and account switch PASS");
            // The SDK is blocked. A signed Mini App launch still has its own identity.
            const launch = {
              auth_date: String(Math.floor(Date.now() / 1000)),
              user: JSON.stringify({ id: 1000000000003, first_name: "Test3" }),
            };
            const secret = createHmac("sha256", "WebAppData")
              .update(testToken)
              .digest();
            const check = Object.entries(launch)
              .map(([k, v]) => k + "=" + v)
              .join("\n");
            const init = new URLSearchParams({
              ...launch,
              hash: createHmac("sha256", secret).update(check).digest("hex"),
            });
            await page.goto(url + "/");
            await page.goto(
              url +
                "/profile#tgWebAppData=" +
                encodeURIComponent(init.toString()),
            );
            await page
              .locator(".profile-card h2")
              .filter({ hasText: "Test3" })
              .waitFor();
            assert.ok(
              external.some((u) =>
                u.includes("telegram.org/js/telegram-web-app"),
              ),
            );
            console.log("Signed Mini App launch without SDK PASS");
            await page.context().setOffline(true);
            await page.goto(url + "/offline-test");
            await page.getByText("Нет подключения", { exact: true }).waitFor();
            await page.screenshot({ path: folder + "/offline.png" });
          }
          console.log(type, "public menu and login PASS");
          await page.close();
        } finally {
          if (engine !== browser) await engine.close();
        }
      }
      docker(["rm", "-f", api]);
      startApi(true);
      await wait(async () => (await fetch(path + "health/live")).ok);
    }
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 700 },
    });
    await ctx.route("https://**/*", (route) => route.abort());
    const p = await ctx.newPage();
    p.setDefaultTimeout(10000);
    const home = await p.goto(url);
    const csp = home.headers()["content-security-policy"];
    assert.match(csp, /img-src 'self' blob: data: https:;/);
    assert.match(csp, /script-src 'self' https:\/\/telegram.org;/);
    assert.match(csp, /connect-src 'self'/);
    const photo = Buffer.from(
      await p.evaluate(() => {
        const c = document.createElement("canvas");
        c.width = 100;
        c.height = 100;
        c.getContext("2d").fillRect(5, 5, 50, 5);
        return c.toDataURL().split(",")[1];
      }),
      "base64",
    );
    const auth = (token) => ({ Authorization: "Bearer " + token });
    const upload = await p.request.post(path + "staff/receipts/media", {
      headers: auth(staff),
      multipart: {
        upload: { name: "lab.png", mimeType: "image/png", buffer: photo },
      },
    });
    assert.equal(upload.ok(), true, "upload " + upload.status());
    const mid = (await upload.json()).id;
    const photoURL = path + "staff/receipts/media/" + mid;
    assert.equal((await p.request.get(photoURL)).status(), 401);
    assert.equal(
      (await p.request.get(photoURL, { headers: auth(guest) })).status(),
      403,
    );
    assert.equal((await p.request.get(path + "media/" + mid)).status(), 404);
    const privateFile = await p.request.get(photoURL, { headers: auth(staff) });
    assert.match(privateFile.headers()["cache-control"], /private, no-store/);
    assert.ok((await privateFile.body()).equals(photo));
    const key = randomUUID();
    const receipt = () =>
      p.request.post(path + "staff/receipts", {
        headers: { ...auth(staff), "Idempotency-Key": key },
        data: {
          image_media_id: mid,
          amount_minor: 26000,
          user_id: uid,
          venue_id: vid,
          accrual_location_id: lid,
        },
      });
    const first = await receipt();
    assert.ok(first.ok(), "receipt " + first.status());
    assert.equal((await first.json()).id, (await (await receipt()).json()).id);
    if (process.env.WEB_QA) {
      await p.goto(url + "/profile");
      await p
        .getByText("Личные данные и лояльность", { exact: true })
        .waitFor();
      await p.screenshot({ path: process.env.WEB_QA + "/profile.png" });
      await p.goto(url + "/more");
      await p.getByText("Помощь → Диагностика").click();
      await p.getByText(/Сервер — доступен/).waitFor();
      await p.screenshot({ path: process.env.WEB_QA + "/diagnostics.png" });
    }
    await p.locator("select").first().selectOption("owner");
    await p.goto(url + "/admin");
    const row = p
      .locator('article[id^="review-"]')
      .filter({ hasText: "26 баллов" });
    await row.getByText("Увеличить чек").click();
    await p.getByText("Увеличить ×2").filter({ visible: true }).click();
    await wait(() =>
      p
        .locator("dialog[open] img")
        .evaluate((i) => i.naturalWidth === 100 && i.src.startsWith("blob:")),
    );
    await p.locator("dialog[open]").getByText("Закрыть").click();
    console.log(
      "Nginx CSP, authenticated receipt, no-store, private image, zoom PASS",
    );
    await p.locator("select").first().selectOption("staff");
    if (process.env.WEB_QA) {
      await p.goto(url + "/staff");
      await p.getByText("Начислить баллы", { exact: true }).first().waitFor();
      await p.screenshot({ path: process.env.WEB_QA + "/staff.png" });
    }
    await p.goto(url + "/staff/scan");
    if (process.env.WEB_QA) {
      await p.evaluate(() => {
        navigator.mediaDevices.getUserMedia = async () => {
          throw new DOMException("Denied", "NotAllowedError");
        };
      });
      await p.getByText("Сканировать QR", { exact: true }).click();
      await p.getByText("Закрыть сканер", { exact: true }).waitFor();
      await p
        .getByText("Разрешите камеру в настройках браузера", { exact: true })
        .waitFor();
      await p.screenshot({ path: process.env.WEB_QA + "/scanner.png" });
      await p.getByText("Закрыть сканер", { exact: true }).click();
    }
    await p.getByLabel("Короткий код").fill(short);
    await p.getByText("Найти клиента", { exact: true }).click();
    await p.getByPlaceholder("460").fill("200");
    await p.getByLabel("Штампы за покупку").fill("0");
    await p
      .getByPlaceholder("460", { exact: true })
      .locator("xpath=ancestor::form")
      .getByText("Рассчитать", { exact: true })
      .click();

    let operation, code, intent;
    let resolveCommit;
    const committed = new Promise((r) => (resolveCommit = r));
    await p.route("**/staff/operations/purchase", async (route) => {
      const response = await route.fetch();
      assert.ok(response.ok(), "purchase " + response.status());
      const body = await response.json();
      operation = body.operation_id || body.id;
      code = route.request().headers()["x-diagnostic-code"];
      intent = route.request().headers()["idempotency-key"];
      resolveCommit();
      // Never deliver the committed response to the page.
    });
    await p.getByText("Подтвердить покупку", { exact: true }).click();
    await Promise.race([committed, p.waitForTimeout(10000)]);
    assert.ok(operation && intent && code);
    const saved = await ctx.storageState();
    assert.ok(JSON.stringify(saved.origins).includes(intent));
    await ctx.close();
    const reopened = await browser.newContext({
      storageState: { cookies: [], origins: saved.origins },
      viewport: { width: 390, height: 700 },
    });
    await reopened.route("https://**/*", (route) => route.abort());
    const next = await reopened.newPage();
    await next.goto(url);
    await next
      .getByText(operation, { exact: false })
      .waitFor({ timeout: 10000 });
    assert.equal(
      sql(
        "SELECT count(*) FROM point_transactions WHERE operation_id='" +
          operation +
          "'",
      ),
      "1",
    );
    assert.equal(
      sql(
        "SELECT count(*) FROM loyalty_operations WHERE idempotency_key='" +
          intent +
          "'",
      ),
      "1",
    );
    const foreign = await next.request.post(path + "me/operation-result", {
      headers: auth(guest),
      data: { kind: "purchase_accrual", key: intent },
    });
    assert.equal((await foreign.json()).operation_id, null);
    // A second, intentional purchase loses its first reply. Its retry must use the same key.
    await next.getByText("Я сверил результат с историей").click();
    await next.locator("select").first().selectOption("staff");
    await next.goto(url + "/staff/scan");
    await next.getByLabel("Короткий код").fill(short);
    await next.getByText("Найти клиента", { exact: true }).click();
    await next.getByPlaceholder("460").fill("201");
    await next.getByLabel("Штампы за покупку").fill("0");
    await next
      .getByPlaceholder("460")
      .locator("xpath=ancestor::form")
      .getByText("Рассчитать", { exact: true })
      .click();
    const attempts = [];
    await next.route("**/staff/operations/purchase", async (route) => {
      const response = await route.fetch();
      const result = await response.json();
      attempts.push([
        route.request().headers()["x-diagnostic-code"],
        route.request().headers()["idempotency-key"],
        result.operation_id || result.id,
      ]);
      if (attempts.length === 1) await route.abort("connectionreset");
      else await route.fulfill({ response });
    });
    await next.getByText("Подтвердить покупку", { exact: true }).click();
    await next
      .getByText("Покупка засчитана", { exact: true })
      .waitFor({ timeout: 10000 });
    assert.equal(attempts.length, 2);
    assert.deepEqual(attempts[0], attempts[1]);
    assert.notEqual(attempts[0][1], intent);
    const traceCode = attempts[0][0];
    assert.equal(
      sql(
        "select count(*) from point_transactions where operation_id='" +
          attempts[0][2] +
          "'",
      ),
      "1",
    );
    assert.ok(
      !JSON.stringify((await reopened.storageState()).origins).includes(
        attempts[0][1],
      ),
    );
    await wait(() =>
      docker(["logs", api])
        .split("\n")
        .some((l) => l.includes(traceCode) && l.includes("rendered")),
    );
    const marker = "test-query-must-not-be-logged";
    await next.request.get(path + "health/live?test=" + marker);
    assert.ok(!docker(["logs", web]).includes(marker));
    const logs = docker(["logs", api]);
    assert.ok(!logs.includes(marker));
    const stages = logs
      .split("\n")
      .filter((l) => l.includes(traceCode))
      .map((l) => JSON.parse(l))
      .map((e) => e.stage || e.event);
    for (const stage of [
      "click",
      "send",
      "network",
      "retry",
      "received",
      "parsed",
      "rendered",
      "request_received",
      "actor_authenticated",
      "transaction_committed",
      "loyalty_result",
      "response_prepared",
    ])
      assert.ok(stages.includes(stage), stage);
    console.log("Retry after COMMIT PASS", traceCode, stages.join(" "));
    const trace = logs.split("\n").filter((l) => l.includes(code));
    for (const stage of [
      "request_received",
      "loyalty_result",
      "transaction_committed",
      "response_prepared",
    ])
      assert.ok(
        trace.some((l) => l.includes(stage)),
        stage,
      );
    assert.ok(
      !logs.includes(intent) && !logs.includes(staff) && !logs.includes(guest),
    );
    console.log(
      "COMMIT, lost purchase response, full context close, fresh login, result ID, single posting, access controls PASS",
      code,
    );
  } finally {
    if (browser) await browser.close();
    for (const container of [web, api, db])
      try {
        docker(["rm", "-f", container]);
      } catch {}
    docker(["network", "rm", name]);
  }
}
main().catch((e) => {
  console.error(e.message.slice(0, 700));
  process.exitCode = 1;
});
