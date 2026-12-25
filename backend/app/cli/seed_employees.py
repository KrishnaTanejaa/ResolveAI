"""CLI command to seed synthetic employees and 2026 leave balances."""

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.services.employee_seed_service import seed_employees


def main() -> None:
    """Run idempotent employee and leave balance seeding."""
    settings = get_settings()
    configure_logging(settings.log_level)

    with SessionLocal() as db:
        summary = seed_employees(db)

    print(
        f"Seed complete: employees(inserted={summary.employees_inserted}, "
        f"updated={summary.employees_updated}, unchanged={summary.employees_unchanged}), "
        f"balances(inserted={summary.balances_inserted}, "
        f"updated={summary.balances_updated}, unchanged={summary.balances_unchanged})"
    )


if __name__ == "__main__":
    main()
