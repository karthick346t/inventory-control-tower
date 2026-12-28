from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.inventory_config import inventory_rules
from app.db.session import dispose_engines, ict_engine, ict_session_factory
from app.features.reporting import ReportingError, refresh_leadership, refresh_vendors


def run_reports(cutoff: datetime) -> int:
    failed = False
    for name, refresh in (("vendor", refresh_vendors), ("leadership", refresh_leadership)):
        try:
            with ict_session_factory.begin() as session:
                if session.get_bind().dialect.name == "postgresql":
                    session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
                result = refresh(session, cutoff)
            print(f"{name} saved={result.saved} unavailable={result.unavailable}")
            if result.issues:
                print(" ".join(f"{key}={count}" for key, count in sorted(result.issues.items())))
                failed = True
        except ReportingError as error:
            print(f"{name} rolled back: {error}")
            failed = True
        except Exception:
            print(f"{name} failed. Check database access and reporting inputs.")
            failed = True
    return int(failed)


def main() -> int:
    try:
        # Hold the guard across both independent commits.
        with ict_engine.begin() as guard:
            if not guard.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext('sobeys.refresh_reporting'))")):
                print("Another reporting run is in progress.")
                return 1
            cutoff = datetime.now(ZoneInfo(inventory_rules.business_clock.local_timezone))
            print(f"Reporting through {cutoff.isoformat()}")
            return run_reports(cutoff)
    except SQLAlchemyError:
        print("Reporting lock unavailable. Check ICT database access.")
        return 1
    finally:
        dispose_engines()


if __name__ == "__main__":
    raise SystemExit(main())
