/* global self, URL, fetch, Response */
// No persistence, interception of API calls or background replay.
self.addEventListener("fetch", (event) => {
  if (
    event.request.mode !== "navigate" ||
    new URL(event.request.url).pathname.startsWith("/api/")
  )
    return;
  event.respondWith(
    fetch(event.request).catch(
      () =>
        new Response(
          '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Нет сети</title><body style="font:18px system-ui;padding:8vw;background:#f6efe7;color:#382315"><h1>Нет подключения</h1><p>Проверьте интернет. Перед повтором операции проверьте историю.</p><a href="/">Открыть приложение</a></body></html>',
          {
            headers: {
              "Content-Type": "text/html; charset=utf-8",
              "Cache-Control": "no-store",
            },
          },
        ),
    ),
  );
});
