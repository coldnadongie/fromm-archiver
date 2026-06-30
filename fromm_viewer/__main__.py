"""Run the viewer as a module: python -m fromm_viewer --archive ./fromm-archive"""
import argparse
import socket
import sys

from .server import run


def _local_ips():
    """Get all LAN-facing IPv4 addresses for this machine."""
    ips = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    # Fallback: connect a dummy socket to find the primary LAN IP
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip not in ips and not ip.startswith("127."):
            ips.insert(0, ip)
    except Exception:
        pass
    return ips


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="fromm-viewer",
        description="Browse a fromm chat archive in your browser.",
    )
    parser.add_argument(
        "--archive", "-a", default="./fromm-archive",
        help="Path to the archive directory (default: ./fromm-archive).",
    )
    parser.add_argument(
        "--host", default="0.0.0.0",
        help="Bind address (default: 0.0.0.0, accessible on LAN).",
    )
    parser.add_argument(
        "--port", "-p", type=int, default=7215,
        help="Port to listen on (default: 7215).",
    )
    parser.add_argument(
        "--no-fan", action="store_true",
        help="Hide fan-sent messages (yours). Also excludes them from zip exports.",
    )
    parser.add_argument(
        "--export-zip", metavar="FILE", default=None,
        help="Export the archive as a zip file and exit. Pair with --no-fan for a "
        "share-friendly copy without your messages.",
    )
    args = parser.parse_args(argv)

    if args.export_zip:
        from .exporter import export_zip
        export_zip(args.archive, args.export_zip, include_fan=not args.no_fan)
        return 0

    run(args.archive, host=args.host, port=args.port, ip_printer=_local_ips,
        include_fan=not args.no_fan)
    return 0


if __name__ == "__main__":
    sys.exit(main())
