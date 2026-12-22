"""Open the Real Estate Evaluator and keep a small window for Quit."""

import os
import sys
import threading
import urllib.request
import webbrowser

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(APP_DIR, "static", "house.ico")
os.chdir(APP_DIR)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

from server import PORT_FILE, make_server  # noqa: E402


def _health(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.5) as response:
            return response.status == 200
    except Exception:
        return False


def _existing_port():
    try:
        with open(PORT_FILE, encoding="utf-8") as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return None


def _apply_icon(root) -> None:
    if not os.path.isfile(ICON):
        return
    try:
        root.iconbitmap(ICON)
    except Exception:
        return


def main() -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    suffix = sys.argv[1] if len(sys.argv) > 1 else ""
    port = _existing_port()
    if port and _health(port):
        webbrowser.open(f"http://127.0.0.1:{port}/" + suffix.lstrip("/"))
        root = tk.Tk()
        _apply_icon(root)
        root.withdraw()
        messagebox.showinfo(
            "Real Estate Evaluator",
            "The evaluator is already open in your browser.",
        )
        return

    server, port = make_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/"
    webbrowser.open(url + suffix.lstrip("/"))

    root = tk.Tk()
    _apply_icon(root)
    root.title("Real Estate Evaluator")
    root.geometry("460x200")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Real Estate Evaluator", font=("Segoe UI", 16, "bold")).pack(anchor="w")
    ttk.Label(
        frame,
        text="The worksheet is open in your browser.\nLeave this window open while you use it. Quit closes it.",
        justify="left",
    ).pack(anchor="w", pady=(10, 16))
    buttons = ttk.Frame(frame)
    buttons.pack(fill="x")

    def open_again() -> None:
        webbrowser.open(url)

    def quit_app() -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()
        try:
            os.remove(PORT_FILE)
        except OSError:
            pass
        root.destroy()

    ttk.Button(buttons, text="Open browser", command=open_again).pack(side="left")
    ttk.Button(buttons, text="Quit", command=quit_app).pack(side="right")
    root.protocol("WM_DELETE_WINDOW", quit_app)
    root.mainloop()


if __name__ == "__main__":
    main()
