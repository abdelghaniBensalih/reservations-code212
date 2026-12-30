#!/usr/bin/env bash
set -euo pipefail

# Sends controlled HTTP traffic through NGINX Ingress and summarizes version split and latency.
# Usage: ./chantier-05/scripts/run-traffic.sh [URL] [HOST_HEADER] [TOTAL_REQUESTS] [DURATION_SECONDS]

BASE_URL="${1:-http://192.168.49.2:31548}"
HOST_HEADER="${2:-reservations.recette.local}"
TOTAL_REQUESTS="${3:-300}"
DURATION_SECONDS="${4:-120}"

python3 - "${BASE_URL}" "${HOST_HEADER}" "${TOTAL_REQUESTS}" "${DURATION_SECONDS}" <<'PY'
import concurrent.futures
import http.client
import sys
import time
from collections import Counter, defaultdict
from urllib.parse import urlparse

base_url = sys.argv[1]
host_header = sys.argv[2]
total_requests = int(sys.argv[3])
duration_seconds = float(sys.argv[4])
routes = ["/materiels", "/reservations"]

parsed = urlparse(base_url)
scheme = parsed.scheme
netloc = parsed.netloc
host = parsed.hostname
port = parsed.port or (443 if scheme == "https" else 80)

counts = Counter()
statuses = Counter()
latencies_by_version = defaultdict(list)
errors = 0

def send_one(idx: int):
    route = routes[idx % len(routes)]
    t0 = time.monotonic()
    conn_cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(host, port, timeout=10)
    try:
        conn.request("GET", route, headers={"Host": host_header, "Connection": "close"})
        resp = conn.getresponse()
        resp.read()
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        version = resp.getheader("X-App-Version", "unknown")
        variant = resp.getheader("X-App-Variant", "unknown")
        return f"{version}:{variant}", resp.status, elapsed_ms, None
    except Exception as exc:
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        return "error:error", 0, elapsed_ms, str(exc)
    finally:
        conn.close()

interval = duration_seconds / max(total_requests, 1)
print(f"Sending {total_requests} requests to {base_url} (Host: {host_header}) over {duration_seconds:.0f}s (~{interval:.2f}s spacing)...")
start = time.monotonic()

futures = []
with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
    for i in range(total_requests):
        target = start + i * interval
        delay = target - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        futures.append(pool.submit(send_one, i))
        if (i + 1) % 50 == 0 or (i + 1) == total_requests:
            print(f"  dispatched {i + 1}/{total_requests} requests (t={time.monotonic() - start:.1f}s)", flush=True)

    for fut in concurrent.futures.as_completed(futures):
        key, status, elapsed_ms, err = fut.result()
        counts[key] += 1
        statuses[status] += 1
        if err is not None:
            errors += 1
        else:
            latencies_by_version[key].append(elapsed_ms)

total_elapsed = time.monotonic() - start
print(f"\nCompleted {total_requests} requests in {total_elapsed:.1f}s (errors={errors})")
print("HTTP status counts:", dict(statuses))
print("Version split:")
for key, cnt in sorted(counts.items()):
    lats = sorted(latencies_by_version.get(key, []))
    if lats:
        avg = sum(lats) / len(lats)
        p95 = lats[max(0, int(round(0.95 * (len(lats) - 1))))]
        print(f"  {key:20s} count={cnt:4d} ({100.0*cnt/total_requests:5.1f}%)  avg={avg:7.1f} ms  p95={p95:7.1f} ms  max={lats[-1]:7.1f} ms")
    else:
        print(f"  {key:20s} count={cnt:4d} ({100.0*cnt/total_requests:5.1f}%)")
PY
