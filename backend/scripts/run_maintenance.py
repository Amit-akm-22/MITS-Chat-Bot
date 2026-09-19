"""
Run knowledge-graph maintenance on demand or from system cron.

This is the broker-free alternative to the Celery beat schedule — useful when you
prefer OS cron over running a `celery beat` process.

Usage (from backend/, project venv active):
    python -m scripts.run_maintenance                 # safe sweep (no deletions)
    python -m scripts.run_maintenance --delete-orphans # also delete singleton orphans

Cron example (02:30 nightly):
    30 2 * * * cd /opt/mits-chatbot/backend && /opt/mits-chatbot/venv/bin/python -m scripts.run_maintenance >> /var/log/mits-graph-maint.log 2>&1
"""

import argparse
import asyncio
import json
import logging

from app.models.database import async_session
from app.services.graph_maintenance import run_nightly_maintenance

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


async def _run(delete_orphans: bool):
    async with async_session() as db:
        report = await run_nightly_maintenance(db, delete_orphan_singletons=delete_orphans)
    print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(description="MITS knowledge-graph maintenance")
    parser.add_argument("--delete-orphans", action="store_true",
                        help="Delete single-mention orphan entities")
    args = parser.parse_args()
    asyncio.run(_run(args.delete_orphans))


if __name__ == "__main__":
    main()
