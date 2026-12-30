"""Start the local service and report readiness to a desktop launcher."""

import errno
from importlib.util import find_spec
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from threading import Event, Thread
import time
import traceback
import venv

HOST = "127.0.0.1"
PORT = 8000


def prepare_environment(root):
    environment = root / ".venv"
    if Path(sys.prefix).resolve() != environment.resolve():
        print("SETUP")
        venv.EnvBuilder(with_pip=True, symlinks=True).create(environment)
        python = str(environment / "bin" / "python3")
        os.execv(python, [python, "-E", "-u", "-B", __file__, str(root)])


def install(command, stopped):
    deadline = time.monotonic() + 300
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=sys.stderr) as child:
        try:
            while not stopped.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, 300)
                try:
                    status = child.wait(timeout=min(0.2, remaining))
                except subprocess.TimeoutExpired:
                    continue
                if status:
                    raise subprocess.CalledProcessError(status, command)
                return
        finally:
            if child.poll() is None:
                child.kill()


def prepare_dependencies(root, stopped):
    if any(find_spec(module) is None for module in ("fastapi", "uvicorn", "httpx", "pydantic", "dotenv")):
        print("SETUP")
        python = [sys.executable, "-E", "-B", "-m"]
        if find_spec("pip") is None:
            install(python + ["ensurepip"], stopped)
        if not stopped.is_set():
            install(python + ["pip", "install", "--no-input", "-r", str(root / "requirements.txt")], stopped)


def serve(root, stopped):
    sys.path.insert(0, str(root))
    import uvicorn

    class LauncherServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started and not stopped.is_set():
                print("READY")

        async def on_tick(self, counter):
            return stopped.is_set() or await super().on_tick(counter)

    print("STARTING")
    with socket.socket() as listener:
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((HOST, PORT))
        except OSError as error:
            if error.errno == errno.EADDRINUSE or getattr(error, "winerror", None) in (10013, 10048):
                print("PORT_BUSY")
                return 1
            raise

        config = uvicorn.Config(
            "backend.main:app", host=HOST, port=PORT, access_log=False,
            timeout_graceful_shutdown=3,
        )
        server = LauncherServer(config)
        server.run(sockets=[listener])
        return 0 if server.started else 1


def stop_setup(_signum, _frame):
    raise SystemExit(0)


def watch_launcher(stopped):
    try:
        os.read(0, 1)
    finally:
        stopped.set()


def main():
    if sys.version_info < (3, 9):
        print("PYTHON_TOO_OLD")
        return 1
    signal.signal(signal.SIGTERM, stop_setup)
    root = Path(sys.argv[1])
    stopped = Event()
    desktop = sys.argv[2:] == ["--desktop"]
    if desktop:
        Thread(target=watch_launcher, args=(stopped,), daemon=True).start()
    try:
        if not desktop:
            prepare_environment(root)
        if not stopped.is_set():
            prepare_dependencies(root, stopped)
    except (OSError, subprocess.SubprocessError):
        traceback.print_exc()
        print("SETUP_FAILED")
        return 1
    if stopped.is_set():
        return 0
    return serve(root, stopped)


if __name__ == "__main__":
    sys.exit(main())
