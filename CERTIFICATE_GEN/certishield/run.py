"""CertiShield entry point.

Usage:
    python run.py            # development server (use waitress for production)
    python run.py --host 0.0.0.0 --port 5000
"""

from __future__ import annotations

import argparse
import os

from app import create_app
from app.config import Config


def build_app():
    app = create_app(Config())
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the CertiShield certificate registry.")
    parser.add_argument("--host", default=os.getenv("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "5000")))
    parser.add_argument("--production", action="store_true", help="Serve with waitress instead of the Flask dev server.")
    args = parser.parse_args()

    app = build_app()

    if args.production:
        from waitress import serve

        print(f"CertiShield running on http://{args.host}:{args.port} (waitress)")
        serve(app, host=args.host, port=args.port, threads=8)
        return

    print(f"CertiShield running on http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=os.getenv("FLASK_DEBUG", "0") == "1")


if __name__ == "__main__":
    main()
