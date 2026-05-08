"""Allow `python -m steam_tracker ...`."""
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from .cli import main

if __name__ == "__main__":
    main()
