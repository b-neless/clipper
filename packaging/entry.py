"""Entry point of the installed Waver.exe (built by packaging/waver.spec)."""

import sys

from app.main import run

if __name__ == "__main__":
    sys.exit(run())
