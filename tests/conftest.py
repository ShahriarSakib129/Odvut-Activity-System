"""Pytest configuration: provide fake-but-valid environment variables BEFORE any
project module is imported (modules read env vars at import time)."""
import os

os.environ.setdefault("ACTIVITY_BOT_TOKEN", "test_activity_token_123")
os.environ.setdefault("GUARD_BOT_TOKEN", "test_guard_token_456")
os.environ.setdefault(
    "DATABASE_URL", "postgresql://test_user:test_pass@localhost:5432/test_db"
)
os.environ.setdefault("GROUP_ID", "-1001234567890")
os.environ.setdefault("ADMIN_ID", "123456789")
os.environ.setdefault("SECRET_KEY", "test-secret-key")
os.environ.setdefault("PUBLIC_URL", "https://test.example.com")
os.environ.setdefault("WEBAPP_URL", "https://test.example.com")
os.environ.setdefault("PORT", "10000")


def pytest_configure(config):
    # Ensure project root is importable
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
