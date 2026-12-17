"""Concurrency benchmark: does the chat endpoint serve requests in parallel?
The real Gemini call in chat.py is synchronous (no `await`) inside an `async def` endpoint. 
A synchronous call blocks the whole event loop, so while one request waits for Gemini, 
no other request can make progress.
This script makes that visible. The fake Gemini sleeps with time.sleep()
to imitate a blocking network call. If the endpoint were truly concurrent,
N simultaneous requests would finish in about one delay. If it blocks,
they finish in about N delays, the same as sending them one by one.
"""
import asyncio
import time

import httpx
from app.main import app
from app.limiter import limiter
from app.routers import chat

limiter.enabled = False
GEMINI_DELAY = 0.2         # seconds: stands in for a real Gemini round
REQUESTS = 10             # how many requests to send

def fake_call_gemini_blocking(contents):
     """
     Imitate the real call; synchronous, and it holds the thread while waiting
     """
     time.sleep(GEMINI_DELAY)
     return "[TRIAGE:GREEN]\nMonitor at home"

async def fake_log_message(session_id, role, content, triage_level="unknown"):
     """
     Fake database write. Must be `async def` because chat.py await it
     """
     pass

chat.gemini.call_gemini = fake_call_gemini_blocking
chat.db.log_message = fake_log_message

async def send_one(client, i):
     """Send a single chat request and check that it succeeded."""
     response = await client.post(
          "/api/chat/message",
          json={"message": "My cat sneezed twice. ", "sessionId": f"bench-{i}" },
     )
     assert response.status_code == 200, f"request {i} returned {response.status_code}"

async def main():
          # ASGITransport sends requests straight into the FastAPI app,in-process,
          # on the same event loop as this script. No server, no port.

          transport = httpx.ASGITransport(app=app)
          async with httpx.AsyncClient(transport=transport, base_url="http://bench") as client:

               #warm_up not counted.
               await send_one(client, -1)

               # 1. Sequential: await each request before sending the next.
                     # time.perf_counter() press the stopwatch: say it reads 100.00
               start = time.perf_counter()
               for i in range(REQUESTS):
                    await send_one(client, i)
               sequential = time.perf_counter () - start
          

               # 2. Concurrent: hand all requests to the event loop at once.
               # [send_one(client, i) for i in range(REQUESTS)]  
                    # result =[]
                    # for i in range(REQUESTS):
                         # result.append(send_one(client, i))              
               start = time.perf_counter()
               await asyncio.gather(*[send_one(client, i) for i in range(REQUESTS)])
               concurrent = time.perf_counter() - start

               # GEMINI_DELAY = 0.2   
               # REQUESTS = 10        
               ideal = GEMINI_DELAY
               print(f"{REQUESTS} requests, fake Gemini blocks for {GEMINI_DELAY:.1f}s each\n")
               print(f"sequential total     {sequential:6.2f} s")
               print(f"concurrent total     {concurrent:6.2f} s")
               print(f"ideal concurrent     {ideal:6.2f} s  (if nothing blocked the event loop)")
               print(f"\nspeed-up from concurrency:     {sequential / concurrent:.2f}x "
                     f"(ideal would be about {REQUESTS}x)")

if __name__ == "__main__":
     asyncio.run(main())
