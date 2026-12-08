import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def interrupt_native(_signum, _frame):
    raise KeyboardInterrupt


def run_container(root, config, *, migrate=False):
    from backend.configuration import ConfigurationError, base_environment, redact

    docker_environment = {
        key: value for key, value in os.environ.items()
        if key.startswith("DOCKER_") or key == "COMPOSE_PROJECT_NAME"
    }
    environment = {**base_environment(), **docker_environment, **config}
    environment.pop("RUN_MODE", None)
    compose = [
        "docker", "compose", "--env-file", os.devnull,
        "-f", str(root / "compose.local-http.yaml"),
    ]

    def run(*arguments):
        try:
            result = subprocess.run(
                [*compose, *arguments], cwd=root, env=environment,
                capture_output=True, encoding="utf-8",
            )
        except FileNotFoundError:
            raise ConfigurationError("Docker Compose is required for RUN_MODE=container.") from None
        output = redact(result.stdout + result.stderr, config)
        if output:
            print(output, end="" if output.endswith("\n") else "\n")
        if result.returncode:
            raise ConfigurationError(
                f"Compose exited with code {result.returncode}; inspect this project's services. "
                "Partial services may remain; no containers or volumes were deleted."
            )

    if migrate:
        run("up", "-d", "--wait", "mysql")
        run("run", "--build", "--rm", "--no-deps", "-T", "api", "python", "-m", "alembic", "upgrade", "head")
    else:
        print("Starting the platform worker; it may process existing Azure tasks even when PAT is disabled.")
        run("up", "-d", "--build", "--wait")
        print(f"Container portal ready: {config['PUBLIC_BASE_URL']}")
        print(
            f"PAT activation={config['PAT_ACTIVATION_AVAILABLE']}; "
            f"renewal={config['PAT_RENEWAL_AVAILABLE']}; worker=running."
        )
    return 0


def main():
    parser = argparse.ArgumentParser(description="Start Sandbox Control using RUN_MODE in .env.")
    parser.add_argument(
        "command", nargs="?", default="start",
        choices=("start", "migrate", "frontend", "native", "native-migrate", "local-http"),
    )
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--port", type=int, help="Port for the standalone frontend test command only.")
    args = parser.parse_args()
    if args.command == "frontend":
        port = args.port if args.port is not None else 5173
        if not 1 <= port <= 65535:
            parser.error("--port must be between 1 and 65535")
        npm = "npm.cmd" if os.name == "nt" else "npm"
        try:
            subprocess.run(
                [npm, "--prefix", "frontend", "run", "dev", "--", "--port", str(port), "--strictPort"],
                cwd=ROOT, check=True,
            )
        except FileNotFoundError:
            parser.exit(1, "npm is required for the frontend command.\n")
        except subprocess.CalledProcessError as error:
            return error.returncode
        except KeyboardInterrupt:
            return 130
        return 0
    if args.port is not None:
        parser.error("Configure WEB_PORT and API_PORT in .env instead of --port.")
    from backend.configuration import ConfigurationError, load_local_settings
    from scripts.native import run_native

    previous_break_handler = None
    try:
        config = load_local_settings(ROOT, args.env_file)
        expected_mode = {"native": "native", "native-migrate": "native", "local-http": "container"}.get(args.command)
        if expected_mode:
            if expected_mode != config["RUN_MODE"]:
                raise ConfigurationError("The legacy command conflicts with RUN_MODE; update .env or use start.")
            print("Legacy command: use scripts\\start.py or scripts\\start.py migrate with RUN_MODE in .env.",
                  file=sys.stderr)
        migrate = args.command in ("migrate", "native-migrate")
        if config["RUN_MODE"] == "container":
            return run_container(ROOT, config, migrate=migrate)
        if os.name == "nt":
            previous_break_handler = signal.signal(signal.SIGBREAK, interrupt_native)
        return run_native(ROOT, config, migrate=migrate)
    except ConfigurationError as error:
        parser.exit(1, f"Startup stopped: {error}\n")
    except KeyboardInterrupt:
        return 130
    finally:
        if previous_break_handler is not None:
            signal.signal(signal.SIGBREAK, previous_break_handler)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
