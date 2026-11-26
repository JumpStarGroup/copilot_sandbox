import argparse
import os
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description="Start a local Sandbox Control environment.")
    modes = parser.add_subparsers(dest="mode", required=True)
    frontend = modes.add_parser("frontend", help="Run Vite for development or mocked browser tests.")
    frontend.add_argument("--port", type=int, default=5173,
                          help="Loopback port (default: 5173).")
    modes.add_parser("local-http", help="Start the approval-only MySQL, API and web stack.")
    args = parser.parse_args()
    if args.mode == "frontend" and not 1 <= args.port <= 65535:
        frontend.error("--port must be between 1 and 65535")

    def run(*command):
        subprocess.run(command, cwd=ROOT, check=True)

    try:
        if args.mode == "frontend":
            npm = "npm.cmd" if os.name == "nt" else "npm"
            run(npm, "--prefix", "frontend", "run", "dev", "--", "--port", str(args.port), "--strictPort")
        else:
            compose = ("docker", "compose", "-f", "compose.local-http.yaml")
            run(*compose, "up", "-d", "--wait", "mysql")
            run(*compose, "run", "--rm", "--no-deps", "-T", "api", "python", "-m", "alembic", "upgrade", "head")
            run(*compose, "up", "-d", "--wait", "api", "web")
            run(*compose, "ps")
            print("Local portal: http://127.0.0.1:8080")
    except FileNotFoundError as error:
        parser.exit(1, f"Required command not found: {error.filename}\n")
    except subprocess.CalledProcessError as error:
        parser.exit(error.returncode, f"Startup stopped: {' '.join(error.cmd)} exited with {error.returncode}.\n")
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
