"""Shared graphical launcher for Windows and Linux."""

import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import subprocess
import sys
from threading import Event, Thread
import venv
import webbrowser

from launcher.serve import HOST, PORT
from product import load_product_name

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
PAGE = f"http://{HOST}:{PORT}/"
ERRORS = {
    "IN_USE": "这个项目的{product_name}启动器已经打开。",
    "PORT_BUSY": f"本机端口 {PORT} 已被占用。关闭占用端口的程序后可重试。",
    "SETUP_FAILED": "无法准备 Python 环境。请检查网络、项目文件夹权限和 Python 安装。",
    "PYTHON_TOO_OLD": "请使用 Python 3.9 或更新版本，然后重试。",
    "PROJECT_MISSING": "找不到项目文件。请在完整的{product_name}项目文件夹中启动。",
}


def lock_environment(handle):
    if WINDOWS:
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def process_options():
    if not WINDOWS:
        return {}
    # Give setup subprocesses a hidden console to inherit as well.
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    return {"startupinfo": startup, "creationflags": subprocess.CREATE_NEW_CONSOLE}


def run_worker(root, events, reader, closing):
    try:
        with reader:
            if sys.version_info < (3, 9):
                events.put("PYTHON_TOO_OLD")
                return
            entry = root / "launcher" / "serve.py"
            if not all(path.is_file() for path in (entry, root / "requirements.txt", root / "backend" / "main.py")):
                events.put("PROJECT_MISSING")
                return

            environment = root / (".venv-windows" if WINDOWS else ".venv-linux")
            environment.mkdir(exist_ok=True)
            python = environment / ("Scripts/python.exe" if WINDOWS else "bin/python3")
            with (environment / ".launcher.lock").open("ab") as handle:
                try:
                    lock_environment(handle)
                except OSError:
                    events.put("IN_USE")
                    return

                if not python.is_file() and not closing.is_set():
                    events.put("SETUP")
                    venv.EnvBuilder(symlinks=not WINDOWS).create(environment)
                if closing.is_set():
                    return

                with subprocess.Popen(
                    [str(python), "-E", "-u", "-B", str(entry), str(root), "--desktop"],
                    cwd=root, stdin=reader, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    encoding="utf-8", errors="replace", **process_options(),
                ) as worker:
                    for line in worker.stdout:
                        events.put(line.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        events.put("SETUP_FAILED")
    finally:
        events.put("EXITED")


class Launcher:
    def __init__(self, window, ttk, product_name):
        self.window = window
        self.product_name = product_name
        self.events = Queue()
        self.closing = Event()
        self.writer = None
        self.ready = False
        self.error = ""

        window.title(f"{product_name}启动器")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(window, padding=20)
        frame.grid()
        self.status = ttk.Label(frame, width=40, wraplength=355, justify="left")
        self.status.grid(columnspan=2, sticky="w", pady=(0, 14))
        self.action = ttk.Button(frame, text="打开网页", command=self.open_or_retry)
        self.action.grid(row=1, column=0, sticky="w")
        ttk.Button(frame, text=f"退出{product_name}", command=self.close).grid(row=1, column=1, sticky="e")
        self.start()
        window.after(60, self.poll)

    def start(self):
        self.ready = False
        self.error = ""
        self.status.configure(text="正在启动本机服务…")
        self.action.state(["disabled"])
        try:
            reader, self.writer = os.pipe()
        except OSError:
            self.status.configure(text="无法启动本机服务，请重试。")
            self.action.configure(text="重试", state="normal")
            return
        Thread(
            target=run_worker, args=(ROOT, self.events, os.fdopen(reader, "rb"), self.closing),
            daemon=True,
        ).start()

    def close_writer(self):
        if self.writer is not None:
            os.close(self.writer)
            self.writer = None

    def close(self):
        if self.closing.is_set():
            return
        self.closing.set()
        if self.writer is None:
            self.window.destroy()
        else:
            self.close_writer()
            self.status.configure(text="正在停止本机服务…")
            self.action.state(["disabled"])

    def open_or_retry(self):
        if not self.ready:
            self.start()
            return
        try:
            opened = webbrowser.open(PAGE)
        except (OSError, webbrowser.Error):
            opened = False
        self.status.configure(text="本机服务正在运行。" if opened else f"请在浏览器中打开 {PAGE}")

    def poll(self):
        while True:
            try:
                message = self.events.get_nowait()
            except Empty:
                break
            if message == "EXITED":
                self.close_writer()
                if self.closing.is_set():
                    self.window.destroy()
                    return
                error = (
                    "本机服务已停止。" if self.ready
                    else f"{self.product_name}启动失败，请检查项目配置和数据文件夹。"
                )
                self.ready = False
                self.status.configure(text=self.error or error)
                self.action.configure(text="重试", state="normal")
            elif not self.closing.is_set():
                self.receive(message)
        self.window.after(60, self.poll)

    def receive(self, message):
        if message == "SETUP":
            self.status.configure(text="首次运行，正在准备 Python 依赖…")
        elif message == "STARTING":
            self.status.configure(text="正在启动本机服务…")
        elif message == "READY":
            self.ready = True
            self.action.configure(text="打开网页", state="normal")
            self.open_or_retry()
        elif message in ERRORS:
            self.error = ERRORS[message].format(product_name=self.product_name)


def show_launcher_error(message, title):
    if WINDOWS:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
    elif shutil.which("zenity"):
        subprocess.run(["zenity", "--error", "--title=" + title, "--text=" + message], check=False)
    elif shutil.which("kdialog"):
        subprocess.run(["kdialog", "--title", title, "--error", message], check=False)
    else:
        print(message, file=sys.stderr)


def main():
    try:
        product_name = load_product_name()
    except RuntimeError as error:
        show_launcher_error(str(error), "本机对话启动器")
        return
    title = f"{product_name}启动器"
    tk_error = f"{product_name}需要带 Tkinter 的 Python。请使用系统的图形安装工具安装后重试。"
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError:
        show_launcher_error(tk_error, title)
        return
    try:
        window = tk.Tk()
    except tk.TclError:
        show_launcher_error(tk_error, title)
        return
    Launcher(window, ttk, product_name)
    window.mainloop()
