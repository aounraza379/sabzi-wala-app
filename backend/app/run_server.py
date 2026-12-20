"""Windows-safe FastAPI server launcher (ensures SelectorEventLoop for psycopg async)."""

from __future__ import annotations

import argparse
import asyncio
import sys

import uvicorn


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    parser = argparse.ArgumentParser(description="Run Sabzi Wala FastAPI server.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if args.reload:
        uvicorn.run("app.main:app", host=args.host, port=args.port, reload=True, loop="asyncio")
    else:
        config = uvicorn.Config("app.main:app", host=args.host, port=args.port, loop="asyncio")
        server = uvicorn.Server(config)
        asyncio.run(server.serve())


if __name__ == "__main__":
    main()
