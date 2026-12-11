# Single-request latency baseline. Measures this project's own overhead only:
# Gemini and MongoDB are replaced with fake functions, so no real network calls.

import time
import statistics
from fastapi.testclient import TestClient

from app.main import app
from app.limiter import limiter
from app.routers import chat 

# ---------- 1. Disable rate limiting ----------
# chat.py is decorated with @limiter.limit("10/minute").
# 3 warm-up + 10 measured = 13 requests; without this, every request from
# the 11th onward returns 429 (verified). We want to time the business logic,
# not the time it takes to be rejected. limiter.enabled = False
limiter.enabled = False


# ---------- 2. Fakes ----------
# Calling the real Gemini API has three problems: it costs money, it is slow
# (hundreds of ms would drown out the few ms of our own code), and every
# response differs, so results would not be comparable.
def fake_call_gemini(content):
     "fake Gemini, return the fixed content without the internet"
     return '[TRIAGE:RED]\nImmediate emergency'

async def fake_log_message(session_id, role, content, triage_level= 'unknown'):
     "fake database"
     pass

# ---------- 3. Swap in the fakes ----------
# This is exactly what pytest's monkeypatch does under the hood: point a name
# inside a module at a different object. The script exits when it finishes,
# so nothing needs to be restored and plain assignment is enough.
chat.gemini.call_gemini = fake_call_gemini
chat.db.log_message = fake_log_message


# Cinet, simulates HTTP in-process: no Uvicorn, no open.
client = TestClient(app)

# Timing helper
WARMUP = 3                  # warn-up runs, not counted
RUNS = 10                   # measured runs

def measure(label, send_request):
     """Call send_request repeatedly and print the median latency in ms
     send_request is a zero-argument funtion; each call send one request.
     """
     # warm_up: the first calls import and fill caches, so they are unrepresentatively slow
     for _ in range(WARMUP):
          send_request()

     samples = []
     for _ in range(RUNS):
          start = time.perf_counter()             # monotonic, high-resolution clock
          response = send_request()
          end = time.perf_counter()

          # If the request did not succeed, the timing is meaningless.
          assert response.status_code == 200, f"{label} returned {response.status_code}"
          samples.append((end - start) * 1000)  # seconds -> milliseconds

     # Median rather than mean: OS scheduling and garbage collection produce
     # occasional outliers. One outlier skews the mean; the median ignores it.
     median = statistics.median(samples)
     print(f"{label:<28} median {median:7.2f} ms "
           f"(min {min(samples):.2f} / max {max(samples):.2f}, {RUNS} runs)")

# run
if __name__ == "__main__":
     print(f"{WARMUP} warm-up runs, {RUNS} measured runs; Gemini and MongoBD are fake\n")


     # Note: GET / is measured as slower than POST.
     # In main.py, read_root is a plain `def`, so FastAPI runs it in a thread
     # pool; the thread hand-off costs more than the endpoint's own work.
     # chat is `async def` and runs directly on the event loop.
     measure(
          "Get /",
          lambda: client.get("/"),
     )

     measure(
          "Post /api/chat/message",
          lambda: client.post(
               "/api/chat/message",
               json={
                    "message": "My dog vomited once this morning",
                    "sessionId": "bench-session",
               },
          ),
     )
     






     
