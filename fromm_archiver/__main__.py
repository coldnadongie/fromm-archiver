"""Run the archiver as a module: python -m fromm_archiver ..."""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
