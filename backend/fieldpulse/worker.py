"""Background worker: pull master data every N minutes, push pending records every 30 s.

Run:  python -m fieldpulse.worker
"""
import logging
import os
import time

from . import sync
from .db import Base, SessionLocal, engine
from .erp import ERPClient

log = logging.getLogger("fieldpulse.worker")
PULL_EVERY = int(os.getenv("FP_PULL_MINUTES", "30")) * 60
PUSH_EVERY = int(os.getenv("FP_PUSH_SECONDS", "30"))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    Base.metadata.create_all(engine)
    last_pull = 0.0
    while True:
        db, erp = SessionLocal(), ERPClient()
        try:
            if time.time() - last_pull >= PULL_EVERY:
                log.info("pull %s", sync.pull_all(db, erp))
                last_pull = time.time()
            out = sync.push_pending(db, erp)
            out["status"] = sync.refresh_order_status(db, erp)
            if any(out.values()):
                log.info("push %s", out)
        except Exception:  # keep the worker alive; errors are in sync_log too
            log.exception("worker cycle failed")
        finally:
            erp.close()
            db.close()
        time.sleep(PUSH_EVERY)


if __name__ == "__main__":
    main()
