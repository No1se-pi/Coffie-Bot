import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { coffeeApi } from "../api/client";
import { BusinessAnalytics } from "../pages/business";
import { AdminEventsPage } from "../pages/admin";

it("keeps the business scope when opening buyers and distinguishes missing items", async () => {
  const user = userEvent.setup();
  const report = vi.spyOn(coffeeApi, "businessReport").mockResolvedValue({
    start: "2026-12-01",
    end: "2026-12-01",
    previous: "2026-11-30",
    zone: "Europe/Moscow",
    boundary: 240,
    dates: ["2026-12-01"],
    staff: null,
    venues: [{ id: "v", name: "Кофейня" }],
    rows: null,
    chart: null,
    products: null,
    totals: [
      { metric: "buyers", n: 2, amount: 15000, average: 7500, period: 0 },
    ],
  });
  render(<BusinessAnalytics days={7} />);
  expect(
    await screen.findByText("Нет данных о составе покупок"),
  ).toBeInTheDocument();
  await user.click(screen.getByText("Период и фильтры"));
  await user.selectOptions(screen.getByLabelText("Заведение"), "v");
  await user.click(screen.getByText("Применить фильтры"));
  const buyers = await screen.findByText("Покупатели");
  expect(buyers.closest("button")).toHaveTextContent("2");
  await user.click(buyers);
  await waitFor(() =>
    expect(report).toHaveBeenLastCalledWith(
      expect.objectContaining({ venue: "v", detail: "buyers", page: 1 }),
    ),
  );
});
it("requests the next audit page from the server", async () => {
  const list = vi
    .spyOn(coffeeApi, "getAdminEvents")
    .mockResolvedValue({ items: [], total: 51, page: 1, page_size: 50 });
  render(<AdminEventsPage />);
  await userEvent.click(await screen.findByText("Далее"));
  await waitFor(() =>
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 })),
  );
});
