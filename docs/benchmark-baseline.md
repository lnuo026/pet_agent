# Performance Baseline

Stage 0 baseline, recorded before any performance work. Its purpose is to be
compared against later runs of the same scripts, not to describe production
latency.

- Recorded: 2026-12-11 (latency), 2026-12-17 (concurrency)
- Code version: commit `bb6e0ba`
- Scripts: `scripts/bench_latency.py`, `scripts/bench_concurrency.py`

## What is measured, and what is not

Both scripts replace Gemini and MongoDB with in-process fakes, and send
requests in-process (`TestClient` / `httpx.ASGITransport`) without Uvicorn or
a network. The numbers therefore measure **this project's own code only**.

They do not include Gemini response time (hundreds of milliseconds to
seconds in practice), MongoDB round trips, network transfer or server
overhead. Real user-facing latency is much higher. Do not quote these
numbers as the API's performance.

Rate limiting is disabled in both scripts (`limiter.enabled = False`);
otherwise requests beyond the 10-per-minute limit return 429 and the timing
would measure rejections.

## Environment

- Machine: Apple M4 Pro (Mac16,8), 48 GB RAM, macOS 15.7.2
- Python 3.14.6
- Dependencies pinned by `uv.lock`: fastapi 0.165.2, starlette 1.10.0,
  httpx 0.29.0, uvicorn 0.55.0, slowapi 0.1.10

## How to reproduce

From the project root:

```bash
uv sync
uv run python -m scripts.bench_latency
uv run python -m scripts.bench_concurrency
```

Expect small differences between runs and machines. Compare runs on the
same machine.

## Results

### 1. Single-request latency

3 warm-up runs, then 10 measured runs; the median is reported.

```
GET /                    median 1.51 ms   (min 1.43 / max 1.94)
POST /api/chat/message   median 1.32 ms   (min 1.21 / max 1.71)
```

`GET /` is slower than `POST` even though it does less work. `read_root` in
`app/main.py` is a plain `def`, so FastAPI runs it in a thread pool; the
thread hand-off costs more than the endpoint itself. `chat` is `async def`
and runs directly on the event loop.

### 2. Concurrency

10 chat requests, each with a fake Gemini that blocks for 0.2 s using
`time.sleep()`, imitating the real synchronous Gemini call.

```
sequential total   2.05 s
concurrent total   2.05 s
ideal concurrent   0.20 s
speed-up from concurrency: 1.00x (ideal ~10x)
```

Sending the requests concurrently gives no speed-up. They are processed one
after another.

### 3. Control experiment

To rule out the measurement tool as the cause, the same harness was run
against two minimal endpoints, 10 concurrent requests each:

```
async def + await asyncio.sleep(0.2)   0.20 s
async def + time.sleep(0.2)            2.05 s
```

The harness can show real concurrency (0.20 s). The 1.00x result comes from
the application code.

Snippet used, run from the project root with `uv run python`:

```python
import asyncio, time, httpx
from fastapi import FastAPI

ctl = FastAPI()

@ctl.post("/nonblocking")
async def nonblocking():
    await asyncio.sleep(0.2)
    return {}

@ctl.post("/blocking")
async def blocking():
    time.sleep(0.2)
    return {}

async def run(path):
    transport = httpx.ASGITransport(app=ctl)
    async with httpx.AsyncClient(transport=transport, base_url="http://x") as c:
        start = time.perf_counter()
        await asyncio.gather(*[c.post(path) for _ in range(10)])
        return time.perf_counter() - start

print(f"nonblocking: {asyncio.run(run('/nonblocking')):.2f} s")
print(f"blocking:    {asyncio.run(run('/blocking')):.2f} s")
```

## Finding

`app/routers/chat.py` calls `gemini.call_gemini(contents)` synchronously
inside the `async def chat` endpoint. While one request waits for Gemini,
the event loop is blocked and no other request can make progress.

With a real Gemini call taking around 2 s, ten users asking at the same
time would mean the last one waits around 20 s. For an emergency triage
service this is the most important performance problem found so far.

## Target

Planned for Stage 9. After the fix, re-run `scripts/bench_concurrency.py`
with the same settings (`GEMINI_DELAY = 0.2`, `REQUESTS = 10`). Expected:

- concurrent total close to 0.20 s
- speed-up close to 10x
- single-request latency not noticeably worse than the numbers above

Record the new results in this file next to the baseline, with date and
commit.
