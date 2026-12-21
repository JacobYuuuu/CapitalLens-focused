import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_capitallens.db")
os.environ["LIVE_DATA_ENABLED"] = "false"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["FRED_API_KEY"] = ""
os.environ["MACRO_DATA_ENABLED"] = "true"  # network calls are mocked in test_macro.py
