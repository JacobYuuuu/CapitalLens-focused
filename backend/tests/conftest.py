import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Each test run gets its own throwaway SQLite file, so runs never see each other's rows (two runs at
# once, or a file left behind by an earlier run, used to make the auth/alerts/watchlist tests flaky).
# Set TEST_DATABASE_URL to run the suite against another database, such as PostgreSQL.
_tmp = tempfile.mkdtemp(prefix="capitallens-tests-")
atexit.register(shutil.rmtree, _tmp, ignore_errors=True)
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["LIVE_DATA_ENABLED"] = "false"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["FRED_API_KEY"] = ""
# Price-data keys in a developer's backend/.env must never reach the tests.
for _k in ("TIINGO_API_KEY", "ALPACA_API_KEY_ID", "ALPACA_API_SECRET_KEY"):
    os.environ[_k] = ""
os.environ["PRICE_PROVIDER"] = "auto"
os.environ["MACRO_DATA_ENABLED"] = "true"  # network calls are mocked in test_macro.py
