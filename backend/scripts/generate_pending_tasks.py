from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.inventory_config import inventory_rules
from app.db.session import dispose_engines, ict_session_factory
from app.features.generation import generate_pending_tasks


def main() -> int:
    if settings.app_env != "local":
        print("Manual generation requires the local environment.")
        return 1
    try:
        zone = ZoneInfo(inventory_rules.business_clock.local_timezone)
        with ict_session_factory() as session:
            counts = generate_pending_tasks(session, lambda: datetime.now(zone))
        print(f"evaluated={counts.evaluated} created={counts.created} refreshed={counts.refreshed} "
              f"skipped={counts.skipped} errors={counts.errors}")
        if counts.errors:
            print(" ".join(f"{name}={value}" for name, value in sorted(counts.reasons.items())))
        return int(bool(counts.errors))
    except Exception:
        print("Task generation failed. Transaction rolled back. Check configuration and database access.")
        return 1
    finally:
        dispose_engines()


if __name__ == "__main__":
    raise SystemExit(main())
