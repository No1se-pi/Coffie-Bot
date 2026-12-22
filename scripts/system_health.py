"""SSH-only operations panel. Run from the production checkout with Docker access."""
import argparse
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "compose.prod.yaml"]
CHECKS = ("balances", "lots", "duplicate_entries", "duplicate_reversals",
          "duplicate_months", "staff_balances", "passes")
FIELDS = ("timestamp", "level", "logger", "request_id", "correlation_id", "operation_id",
          "diagnostic_code","build","stage","flow","app_version","platform","width","elapsed",
          "event", "service", "attempts", "duration_ms", "outcome", "error_code", "status")


def run(*args, data=None):
    try:
        proc = subprocess.run(args, cwd=ROOT, input=data, text=True, capture_output=True, timeout=15)
        return proc.stdout.strip() if not proc.returncode else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def log_stats(lines, search):
    errors = client_errors = frontend_errors = 0
    platforms = {}
    hits = []
    durations = []
    replays = conflicts = 0
    auth_errors = access_errors = upload_errors = merge_errors = 0
    for line in lines:
        try:
            row = json.loads(line[line.index("{"):])
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if row.get("event") == "client_observation":
            platform = row.get("platform")
            build = row.get("build")
            if platform in ("browser", "pwa", "ios", "android", "web", "tdesktop", "macos", "weba", "webk", "unknown") and re.fullmatch(r"[0-9]{8}[.][0-9]{1,3}", str(build)):
                bucket = platforms.setdefault(f"{platform}/{build}", {"loads": [], "errors": {}})
                stage = row.get("stage")
                elapsed = row.get("elapsed")
                if row.get("flow") == "app" and stage == "ready" and isinstance(elapsed, int):
                    bucket["loads"].append(elapsed)
                if stage in ("exception","react","chunk","network","failed","stale","timeout","rejected","camera"):
                    bucket["errors"][stage] = bucket["errors"].get(stage, 0) + 1
        if row.get("event")=="client_observation" and row.get("stage") in ("exception","react","chunk","network","failed","stale","timeout","rejected","camera"):
            frontend_errors+=1
        if row.get("event") == "http_request":
            client_errors+=int(str(row.get("status","")).startswith("4"))
            # Count failures by route family, never use customer IDs as metric labels.
            route = str(row.get("route", ""))
            status = str(row.get("status", ""))
            if status.startswith(("4", "5")):
                auth_errors += int(status == "401" or "/auth/" in route)
                access_errors += int(status == "403")
                upload_errors += int(route.endswith("/media"))
                merge_errors += int("/customer-merge/" in route)
                conflicts += int(status == "409" and "idempotency" in str(row.get("error_code", "")))
            errors += int(str(row.get("status", "")).startswith("5"))
            if isinstance(row.get("duration_ms"), (float, int)):
                durations.append(row["duration_ms"])
        # Project only safe scalar codes. Never echo log messages or payloads.
        safe = {k: row[k] for k in FIELDS if k in row and row[k] is not None
                and re.fullmatch(r"[A-Za-z0-9._:+-]{1,96}", str(row[k]))}
        if search and search in map(str, safe.values()):
            hits.append(safe)
        replays += int(row.get("outcome") == "replay")
    durations.sort()
    percentiles={"p%d_ms"%p:durations[(len(durations)*p-1)//100] if durations else None for p in (50,95,99)}
    for bucket in platforms.values():
        loads = sorted(bucket.pop("loads"))
        bucket.update(samples=len(loads), average_ms=sum(loads)//len(loads) if loads else None,
                      p95_ms=loads[(len(loads)*95-1)//100] if loads else None)
    return {"platforms": platforms, **percentiles,"http_4xx":client_errors,"frontend_errors":frontend_errors,"http_5xx": errors, "requests": len(durations), "replays": replays,
            "idempotency_conflicts": conflicts, "auth_errors": auth_errors,
            "permission_denials": access_errors, "media_endpoint_errors": upload_errors,
            "merge_endpoint_errors": merge_errors,
            "max_ms": max(durations, default=None), "matches": hits[-50:]}


def inspect(search):
    services = {}
    for service in ("backend", "worker", "bot", "frontend", "db"):
        cid = run(*COMPOSE, "ps", "-q", service)
        value = run("docker", "inspect", "-f", "{{.State.Health.Status}} {{.State.StartedAt}} {{.Image}}", cid)
        services[service] = value or "unavailable"
    sql = (ROOT / "scripts/integrity.sql").read_text()
    raw = run(*COMPOSE, "exec", "-T", "db", "sh", "-c",
              'exec psql -X -Atq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"', data=sql)
    finance = json.loads(raw) if raw else {}
    logs = run(*COMPOSE, "logs", "--no-color", "--no-log-prefix", "--since", "15m",
               "--tail", "5000", "backend", "worker", "bot")
    stats = log_stats(logs.splitlines(), search)
    alarms = [s for s, v in services.items() if not v.startswith("healthy ")]
    if not finance:
        alarms.append("database_check")
    alarms.extend(k for k in CHECKS if finance.get(k))
    if finance.get("queue_lag_seconds", 0) > int(os.getenv("OPS_LAG_SECONDS", "900")):
        alarms.append("queue")
    if stats["http_5xx"] >= int(os.getenv("OPS_HTTP_ERRORS", "5")):
        alarms.append("http_5xx")
    disk = shutil.disk_usage(ROOT)
    free = disk.free // 1048576
    fs = os.statvfs(ROOT)
    inode = 100 - 100 * fs.f_favail / fs.f_files if fs.f_files else 0
    alarms.extend(storage_alerts(free, disk.total // 1048576, inode))
    if free < int(os.getenv("OPS_FREE_MB", "1500")):
        alarms.append("disk")
    proxy = run("systemctl", "is-active", "nginx")
    backup = run("systemctl", "show", "coffie-telegram-backup.service", "-p", "Result", "--value")
    if proxy != "active":
        alarms.append("proxy")
    if backup != "success":
        alarms.append("backup")
    return {"checkout": run("git", "rev-parse", "HEAD"), "services": services,
            "proxy": proxy, "backup_result": backup, "free_mb": free, "finance": finance,
            "last_15m": stats, "alarms": sorted(alarms)}


def storage_alerts(free, total, inode_percent):
    alarms = []
    for threshold in (20, 10):
        if free * 100 < total * threshold:
            alarms.append(f"disk_under_{threshold}pct")
    for threshold in (3, 1):
        if free < threshold * 1024:
            alarms.append(f"disk_under_{threshold}GiB")
    if inode_percent >= 90:
        alarms.append("inode_critical")
    return alarms


def notify(alarms, state, now, send):
    # One combined message per change, with a global rate limit and reminders.
    previous = state.get("alarms", [])
    elapsed = now - state.get("time", 0)
    if elapsed < 300 or (previous == alarms and
                         (not alarms or elapsed < int(os.getenv("OPS_COOLDOWN", "3600")))):
        return state
    recovered = sorted(set(previous) - set(alarms))
    send("Coffie Bot | alerts " + (", ".join(alarms) or "none") +
         " | recovered " + (", ".join(recovered) or "none"))
    return {"alarms": alarms, "time": now}


def send_technical(message):
    # Dedicated bot and chat only. Do not fall back to application credentials.
    token = os.environ["OPS_TELEGRAM_TOKEN"]
    chat = os.environ["OPS_TELEGRAM_CHAT"]
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"-?\d+", chat):
        raise ValueError("Invalid technical configuration")
    request = Request("https://api.telegram.org/bot" + token + "/sendMessage",
                      data=json.dumps({"chat_id": chat, "text": message}).encode(),
                      headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=8) as response:
        if not json.load(response)["ok"]:
            raise RuntimeError("Delivery failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--search")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    report = inspect(args.search)
    print(json.dumps(report, indent=2))
    if args.notify:
        import fcntl
        os.umask(0o077)
        folder = Path.home() / ".coffie-ops"
        folder.mkdir(exist_ok=True, mode=0o700)
        path = folder / "state.json"
        with (folder / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = json.loads(path.read_text()) if path.exists() else {}
            now = time.time()
            samples = [s for s in state.get("samples", []) if now-3600 <= s[0] <= now]
            if samples and max(s[1] for s in samples)-report["free_mb"] >= 1024:
                report["alarms"].append("disk_growth_1GiB_hour")
            try:
                updated = notify(report["alarms"], state, time.time(), send_technical)
            except Exception:
                raise SystemExit("Technical channel unavailable. Check OPS configuration.") from None
            updated = dict(updated, samples=(samples + [[now, report["free_mb"]]])[-120:])
            if updated != state:
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(updated))
                temp.replace(path)
    raise SystemExit(1 if report["alarms"] else 0)
