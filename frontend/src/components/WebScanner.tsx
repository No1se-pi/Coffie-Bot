import { useEffect, useRef, useState } from "react";
import jsQR from "jsqr";
export function validCode(value: string) {
  return /^(?:coffee-(?:pass|reward):v1:)?[A-Za-z0-9_-]{43}$/.test(value);
}
export function WebScanner({
  onRead,
  close,
}: {
  onRead: (value: string) => void;
  close: () => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [message, set] = useState("");
  const [front, flip] = useState(false);
  const [attempt, retry] = useState(0);
  const handler = useRef(onRead);
  const read = useRef<
    (source: CanvasImageSource, w: number, h: number) => boolean
  >(() => false);
  useEffect(() => {
    handler.current = onRead;
  }, [onRead]);
  useEffect(() => {
    let stopped = false,
      stream: MediaStream | undefined,
      timer: number | undefined;
    function stop() {
      stopped = true;
      clearTimeout(timer);
      stream?.getTracks().forEach((t) => t.stop());
    }
    const player = video.current;
    const canvas = document.createElement("canvas");
    read.current = (source, w, h) => {
      if (stopped) return false;
      const scale = Math.min(1, 960 / Math.max(w, h));
      canvas.width = w * scale;
      canvas.height = h * scale;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      if (!ctx) return false;
      ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
      const value = jsQR(
        ctx.getImageData(0, 0, canvas.width, canvas.height).data,
        canvas.width,
        canvas.height,
      )?.data;
      if (!value) return false;
      if (validCode(value)) {
        stop();
        handler.current(value);
      } else set("Это не QR программы лояльности");
      return true;
    };
    async function start() {
      if (!navigator.mediaDevices?.getUserMedia || !player) {
        set("Камера недоступна. Выберите фото.");
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: front ? "user" : "environment" } },
          audio: false,
        });
        if (stopped || document.hidden) {
          stop();
          return;
        }
        player.srcObject = stream;
        await player.play();
        function frame() {
          if (stopped || document.hidden || !player) return;
          if (player.readyState >= 2)
            read.current(player, player.videoWidth, player.videoHeight);
          if (!stopped) timer = window.setTimeout(frame, 250);
        }
        frame();
      } catch (e) {
        if (!stopped)
          set(
            e instanceof DOMException && e.name === "NotAllowedError"
              ? "Разрешите камеру в настройках браузера"
              : e instanceof DOMException && e.name === "NotFoundError"
                ? "Камера не найдена"
                : "Камера занята или недоступна",
          );
        stream?.getTracks().forEach((t) => t.stop());
      }
    }
    void start();
    function hide() {
      if (document.hidden) {
        stream?.getTracks().forEach((t) => t.stop());
        clearTimeout(timer);
        set("Камера остановлена");
      }
    }
    document.addEventListener("visibilitychange", hide);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", hide);
    };
  }, [front, attempt]);
  return (
    <section>
      <video
        ref={video}
        playsInline
        muted
        style={{ width: "100%", maxHeight: 320 }}
      />
      <p role="status">{message}</p>
      <button
        type="button"
        className="button"
        onClick={() => {
          set("");
          flip(!front);
        }}
      >
        Сменить камеру
      </button>
      <button
        type="button"
        className="button"
        onClick={() => {
          set("");
          retry(attempt + 1);
        }}
      >
        Повторить
      </button>
      <label>
        Выбрать фото QR
        <input
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={async (event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (!file) return;
            if (file.size > 10000000) {
              set("Выберите фото до 10 МБ");
              return;
            }
            try {
              const bitmap = await createImageBitmap(file);
              try {
                if (!read.current(bitmap, bitmap.width, bitmap.height))
                  set("QR не распознан");
              } finally {
                bitmap.close();
              }
            } catch {
              set("Не удалось прочитать фото");
            }
          }}
        />
      </label>
      <button type="button" className="button" onClick={close}>
        Закрыть сканер
      </button>
    </section>
  );
}
