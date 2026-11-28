#!/usr/bin/python3
"""Launch Alpaca OS from a checkout, including from the application menu."""

import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
runpy.run_module("alpaca_os", run_name="__main__")
