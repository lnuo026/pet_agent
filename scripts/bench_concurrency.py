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
GMINI_DELAY = 0.2         # seconds: stands in for a real Gemini round
REQUESTS = 10             # how many requests to send

def fake_call_gemini_blocking(contents):
     """
     Imitate the real call; synchronous, and it holds the thread while waiting
     """
     time.sleep(GMINI_DELAY)

async def fake_log_message(session_id, role, content, triage_level="unknown"):
     """
     Fake database write. Must be `async def` because chat.py await it
     """
     pass