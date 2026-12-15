"""Render / dependency / environment configuration tests."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_render_yaml_valid_and_correct():
    try:
        import yaml
    except ImportError:
        pytest.skip("pyyaml not installed")
    data = yaml.safe_load((ROOT / "render.yaml").read_text())
    assert data["services"][0]["type"] == "web"
    svc = data["services"][0]
    assert svc["startCommand"] == "python run.py"
    assert svc["healthCheckPath"] == "/health"
    assert "DATABASE_URL" in {e["key"] for e in svc["envVars"]}
    assert "ACTIVITY_BOT_TOKEN" in {e["key"] for e in svc["envVars"]}
    assert "GUARD_BOT_TOKEN" in {e["key"] for e in svc["envVars"]}


def test_requirements_parse_and_versions():
    text = (ROOT / "requirements.txt").read_text()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    pinned = {}
    for ln in lines:
        # skip "-r" references
        if ln.startswith("-r"):
            continue
        name, _, ver = ln.partition("==")
        assert ver, f"unpinned dependency: {ln}"
        pinned[name.lower()] = ver
    # Core packages actually imported by the unified code.
    for pkg in ["flask", "gunicorn", "psycopg2-binary", "requests", "python-telegram-bot"]:
        assert pkg in pinned, f"missing dependency {pkg}"


def test_runtime_txt_present():
    rt = (ROOT / "runtime.txt").read_text().strip()
    assert rt.startswith("python-")


def test_env_example_documents_required_vars():
    example = (ROOT / ".env.example").read_text()
    for var in [
        "ACTIVITY_BOT_TOKEN", "GUARD_BOT_TOKEN", "DATABASE_URL",
        "GROUP_ID", "ADMIN_ID", "SECRET_KEY", "PUBLIC_URL",
    ]:
        assert var in example, f".env.example missing {var}"


def test_gitignore_excludes_secrets():
    gitignore = (ROOT / ".gitignore").read_text()
    for pattern in [".env", "__pycache__/", "venv/"]:
        assert pattern in gitignore
