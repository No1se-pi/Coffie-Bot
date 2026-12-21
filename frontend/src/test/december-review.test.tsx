import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiError, coffeeApi } from "../api/client";
import { AccrualReviews } from "../pages/admin";
import { scanQrWithTelegram, closeTelegramScanner } from "../telegram";
import { StaffProfilePage } from "../pages/staff";

it("reviews a purchase only after confirmation and refreshes the queue", async () => {
  const user = userEvent.setup();
  vi.spyOn(coffeeApi, "accrualHistory").mockResolvedValue([]);
  const list = vi
    .spyOn(coffeeApi, "pendingAccruals")
    .mockResolvedValueOnce([
      {
        id: "purchase",
        occurred_at: "2026-12-01T10:00:00Z",
        customer: "Гость",
        staff: "Бариста",
        venue: "Кофейня",
        location: "Центр",
        points_delta: 20,
        purchase_amount_minor: 20000,
      },
    ])
    .mockResolvedValue([]);
  const review = vi
    .spyOn(coffeeApi, "reviewAccrual")
    .mockResolvedValue(
      {} as Awaited<ReturnType<typeof coffeeApi.reviewAccrual>>,
    );
  render(<AccrualReviews />);
  await user.click(await screen.findByText("Подтвердить"));
  expect(screen.getByText("Чек не прикреплён")).toBeInTheDocument();
  expect(review).not.toHaveBeenCalled();
  await user.click(screen.getByText("Да, продолжить"));
  await waitFor(() => expect(list).toHaveBeenCalledTimes(2));
  expect(review).toHaveBeenCalledWith("purchase", true, expect.any(String));
  expect(screen.queryByText("Подтвердить")).toBeNull();
});

it("does not require a personnel position for a tip link", async () => {
  const user = userEvent.setup();
  vi.spyOn(coffeeApi, "getTipProfile").mockResolvedValue({
    display_name: "Бариста",
    position: "",
    bio: "",
    tip_url: "",
    moderation_status: "draft",
    tip_qr_media_id: "qr",
  });
  const save = vi
    .spyOn(coffeeApi, "saveTipProfile")
    .mockImplementation(async (p) => p);
  render(<StaffProfilePage />);
  await user.click(await screen.findByText("Убрать QR"));
  await user.type(
    screen.getByPlaceholderText("https://"),
    "https://example.org/tip",
  );
  await user.click(screen.getByText("Сохранить изменения"));
  expect(save).toHaveBeenCalledWith(
    expect.objectContaining({
      tip_url: "https://example.org/tip",
      tip_qr_media_id: null,
    }),
  );
});
it("explains self review and loads only the linked private receipt", async () => {
  const item = {
    id: "own",
    occurred_at: "2026-12-01T10:00:00Z",
    staff: "Сотрудник",
    location: "Центр",
    venue: "Кафе",
    customer: "Анна",
    points_delta: 70,
    purchase_amount_minor: 70000,
  };
  vi.spyOn(coffeeApi, "pendingAccruals").mockResolvedValue([
    {
      ...item,
      blocked_reason: "Нужен другой администратор",
      image_media_id: "photo",
    },
  ]);
  vi.spyOn(coffeeApi, "accrualHistory").mockResolvedValue([]);
  const photo = vi
    .spyOn(coffeeApi, "getReceiptPhoto")
    .mockRejectedValue(new Error("network"));
  render(<AccrualReviews />);
  expect(
    await screen.findByText("Нужен другой администратор"),
  ).toBeInTheDocument();
  expect(screen.queryByText("Подтвердить")).toBeNull();
  expect(screen.queryByText("Отклонить")).toBeNull();
  expect(
    await screen.findByText(/Не удалось загрузить чек/),
  ).toBeInTheDocument();
  expect(photo).toHaveBeenCalledWith("photo");
  expect(screen.queryByText("Чек не прикреплён")).toBeNull();
});
it("keeps manual lookup available when Telegram scanner methods throw", () => {
  const previous = window.Telegram;
  const unsupported = () => {
    throw new Error("WebAppMethodUnsupported");
  };
  try {
    window.Telegram = {
      WebApp: { showScanQrPopup: unsupported, closeScanQrPopup: unsupported },
    };
    expect(scanQrWithTelegram(vi.fn())).toBe(false);
    expect(closeTelegramScanner).not.toThrow();
  } finally {
    window.Telegram = previous;
  }
});
it("resolves a lost review response with the original operation key", async () => {
  const user = userEvent.setup();
  vi.spyOn(coffeeApi, "accrualHistory").mockResolvedValue([]);
  vi.spyOn(coffeeApi, "pendingAccruals")
    .mockResolvedValueOnce([
      {
        id: "a",
        occurred_at: "2026-12-01T10:00:00Z",
        customer: "Анна",
        staff: "Саша",
        venue: "Кафе",
        location: "Центр",
        points_delta: 20,
        purchase_amount_minor: 20000,
      },
    ])
    .mockResolvedValue([]);
  const review = vi
    .spyOn(coffeeApi, "reviewAccrual")
    .mockRejectedValueOnce(new ApiError("Связь потеряна", { status: 0 }))
    .mockResolvedValue(
      {} as Awaited<ReturnType<typeof coffeeApi.reviewAccrual>>,
    );
  render(<AccrualReviews />);
  await user.click(await screen.findByText("Подтвердить"));
  await user.click(screen.getByText("Да, продолжить"));
  await screen.findByText("Начисление подтверждено");
  expect(review).toHaveBeenCalledTimes(2);
  expect(review.mock.calls[0]).toEqual(review.mock.calls[1]);
});
