#!/usr/bin/env python3
"""Compatibility entry point for the maintained existing-Project deployer."""

import runpy
import sys
from pathlib import Path


if __name__ == "__main__":
    print("Deprecated: use deploy_backlog_complete.py with an existing Project and --source-yaml.", file=sys.stderr)
    runpy.run_path(str(Path(__file__).with_name("deploy_backlog_complete.py")), run_name="__main__")
