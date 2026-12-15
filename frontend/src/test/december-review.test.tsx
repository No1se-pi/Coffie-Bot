import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { coffeeApi } from "../api/client";
import { AccrualReviews } from "../pages/admin";
import { StaffProfilePage } from "../pages/staff";

it("reviews a purchase only after confirmation and refreshes the queue", async () => {
  const user = userEvent.setup();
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
