from datetime import UTC, datetime


def get_now() -> datetime:
    """Current time as an aware UTC datetime. Overridden in tests."""
    return datetime.now(UTC)
