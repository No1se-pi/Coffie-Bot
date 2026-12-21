"""Only the local QA fixture, no real Telegram or production URLs."""

import asyncio
import math
from time import perf_counter

import httpx


async def run() -> None:
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:18641/api/v1/", trust_env=False, timeout=12
    ) as c:
        login = await c.post("auth/telegram", json={"init_data": ""})
        login.raise_for_status()
        c.headers["Authorization"] = "Bearer " + login.json()["access_token"]

        async def sample(i: int) -> tuple[float, int]:
            start = perf_counter()
            response = await c.get(("me/card", "me/wallets", "me/history")[i % 3])
            return (perf_counter() - start) * 1000, response.status_code

        for clients in (1, 5, 10, 25, 50):
            start = perf_counter()
            results = []
            for wave in range(max(3, 60 // clients)):
                results.extend(await asyncio.gather(*(sample(i + wave) for i in range(clients))))
            durations = sorted(t for t, _ in results)
            print(
                clients,
                len(results),
                sum(code != 200 for _, code in results),
                round(len(results) / (perf_counter() - start), 1),
                *(round(durations[math.ceil(len(results) * q / 100) - 1], 1) for q in (50, 95, 99)),
                flush=True,
            )


if __name__ == "__main__":
    asyncio.run(run())
