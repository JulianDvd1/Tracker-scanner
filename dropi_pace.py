"""Shared backpressure via neutral GitHub checks scoped to a single scan."""
import os
import time
import requests

ROOT = "https://api.github.com/repos/JulianDvd1/Tracker-scanner"


def wait_seconds(events, shard, now):
    # Each shard reports its two most recent limits. Never count one twice.
    recent = {i: [t for t in times if 0 <= now-t < 420]
              for i, times in events.items()}
    latest = sorted((max(ts) for ts in recent.values() if ts), reverse=True)
    if not latest:
        return 0
    if len(latest) >= 3 and latest[0] - latest[2] <= 120:
        pause = latest[0] + 300 - now + shard * 3
        if pause > 0:
            return pause
    if sum(t > now - 180 for ts in recent.values() for t in ts) >= 2:
        # Alternate groups of four, allowing both nodes to keep progressing.
        if int(now // 60) % 2 != shard % 2:
            return 60 - now % 60 + shard * 0.5
    return 0


class Pace:
    def __init__(self, shard):
        self.shard = shard
        self.events = {}
        self.poll_at = self.degraded_until = 0
        self.check_id = None
        self.count = self.vip = self.network = 0
        self.started = time.time()
        self.scan = os.getenv("SCAN_ID", "")
        self.name = "Dropi pacing " + self.scan
        self.repo = ROOT + ("-worker2" if shard >= 4 else "")
        self.client = requests.Session()
        token = os.getenv("PACE_TOKEN")
        self.enabled = bool(token and self.scan and self.scan != "manual")
        if self.enabled:
            self.client.headers["Authorization"] = "Bearer " + token

    def degraded(self, error):
        self.degraded_until = time.time() + 120
        print(f"[Ritmo] Coordinación parcial ({type(error).__name__}), ritmo conservador", flush=True)

    def limit(self, vip):
        self.count += 1
        self.vip += int(vip)
        times = self.events[self.shard] = (self.events.get(self.shard, []) + [int(time.time())])[-2:]
        if not self.enabled:
            return
        data = dict(name=self.name, status="completed", conclusion="neutral",
                    output=dict(title=f"Shard {self.shard} · HTTP 429 × {self.count}",
                                summary=" ".join(map(str, [self.shard, *times]))))
        url = self.repo + "/check-runs"
        try:
            if self.check_id:
                response = self.client.patch(f"{url}/{self.check_id}", json=data, timeout=8)
            else:
                data["head_sha"] = os.environ["GITHUB_SHA"]
                response = self.client.post(url, json=data, timeout=8)
            response.raise_for_status()
            self.check_id = response.json()["id"]
        except (requests.RequestException, ValueError, KeyError) as error:
            self.degraded(error)

    def poll(self):
        for repo in (ROOT, ROOT + "-worker2"):
            try:
                response = self.client.get(repo + "/commits/main/check-runs",
                    params={"check_name": self.name, "filter": "all"}, timeout=8)
                response.raise_for_status()
                for item in response.json()["check_runs"]:
                    if item["app"]["slug"] != "github-actions":
                        continue
                    i, *ts = map(int, item["output"]["summary"].split())
                    if i != self.shard and ts and max(ts) >= max(self.events.get(i, [0])):
                        self.events[i] = ts[-2:]
            except (requests.RequestException, ValueError, TypeError, KeyError) as error:
                self.degraded(error)

    def before(self):
        while True:
            if self.enabled and time.time() >= self.poll_at:
                self.poll_at = time.time() + 45
                self.poll()
            delay = wait_seconds(self.events, self.shard, time.time())
            if delay <= 0:
                return
            print(f"[Ritmo] Pausa compartida {delay:.0f}s", flush=True)
            time.sleep(delay)

    def summary(self):
        line = (f"Shard {self.shard} | 429: {self.count} (VIP: {self.vip}) | "
                f"Errores de red: {self.network} | Duración: {(time.time()-self.started)/60:.1f} min")
        print(line)
        if os.getenv("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
                print(line, file=f)
