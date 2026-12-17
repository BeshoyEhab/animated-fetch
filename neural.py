"""Compatibility entry point: `python neural.py [auto|big|small]` keeps working."""

import sys

from animated_fetch.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
