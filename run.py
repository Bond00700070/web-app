"""Convenience launcher equivalent to `python -m booktrans.cli`."""
import sys
from booktrans.cli import main

if __name__ == "__main__":
    sys.exit(main())
