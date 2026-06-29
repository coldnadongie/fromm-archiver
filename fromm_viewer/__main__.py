"""Run the viewer as a module: python -m fromm_viewer --archive ./fromm-archive"""
import argparse
import sys

from .server import run


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="fromm-viewer",
        description="Browse a fromm chat archive in your browser.",
    )
    parser.add_argument(
        "--archive",
        "-a",
        default="./fromm-archive",
        help="Path to the archive directory (default: ./fromm-archive).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind address (default: 127.0.0.1). Use 0.0.0.0 to expose on LAN.",
    )
    parser.add_argument(
        "--port",
        "-p",
        type=int,
        default=7215,
        help="Port to listen on (default: 7215).",
    )
    args = parser.parse_args(argv)
    run(args.archive, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
