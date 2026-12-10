import logging
import secrets
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.parse import urlsplit

from base import AdHandler, PeerProxyServer


class AdBlockerFrontend:
    def __init__(self, root):
        self.root = root
        self.logger = logging.getLogger(__name__)
        self.peer_server = None
        self.server_thread = None
        self.browser_thread = None
        self.browser_stop_event = None
        self.closing = False

        root.title("Peer Ad Blocker")
        root.geometry("660x570")
        root.minsize(580, 500)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.server_host = tk.StringVar(value="0.0.0.0")
        self.server_port = tk.StringVar(value="8899")
        self.peer_token = tk.StringVar()
        self.client_host = tk.StringVar()
        self.client_port = tk.StringVar(value="8899")
        self.client_token = tk.StringVar()
        self.website_url = tk.StringVar(value="https://example.com")
        self.status = tk.StringVar(value="Choose a role to get started.")

        self._build_ui()

    def _build_ui(self):
        container = ttk.Frame(self.root, padding=20)
        container.pack(fill="both", expand=True)
        container.columnconfigure(0, weight=1)

        ttk.Label(
            container, text="Peer Ad Blocker", font=("Segoe UI", 19, "bold")
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            container,
            text="Host an ad-blocking proxy or browse through another device.",
            wraplength=600,
        ).grid(row=1, column=0, sticky="w", pady=(3, 16))

        host_frame = ttk.LabelFrame(
            container, text="This device blocks ads", padding=12
        )
        host_frame.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        host_frame.columnconfigure(1, weight=1)
        self._field(host_frame, "Bind address", self.server_host, 0)
        self._field(host_frame, "Port", self.server_port, 1)

        server_buttons = ttk.Frame(host_frame)
        server_buttons.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 4))
        self.start_server_button = ttk.Button(
            server_buttons, text="Start proxy", command=self.start_proxy
        )
        self.start_server_button.pack(side="left")
        self.stop_server_button = ttk.Button(
            server_buttons,
            text="Stop proxy",
            command=self.stop_proxy,
            state="disabled",
        )
        self.stop_server_button.pack(side="left", padx=(8, 0))

        ttk.Label(host_frame, text="Peer token").grid(
            row=3, column=0, sticky="w", pady=(6, 0)
        )
        ttk.Entry(
            host_frame, textvariable=self.peer_token, state="readonly"
        ).grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=(6, 0))
        ttk.Button(
            host_frame, text="Copy token", command=self.copy_token
        ).grid(row=4, column=1, sticky="e", pady=(6, 0))
        ttk.Label(
            host_frame,
            text="Clients connect using this device's LAN IP, not 0.0.0.0.",
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))

        client_frame = ttk.LabelFrame(container, text="Browse a website", padding=12)
        client_frame.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        client_frame.columnconfigure(1, weight=1)
        self._field(client_frame, "Peer address", self.client_host, 0)
        self._field(client_frame, "Port", self.client_port, 1)
        self._field(client_frame, "Peer token", self.client_token, 2, show="*")
        self._field(client_frame, "Website URL", self.website_url, 3)

        browser_buttons = ttk.Frame(client_frame)
        browser_buttons.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.start_browser_button = ttk.Button(
            browser_buttons,
            text="Browse through peer",
            command=self.start_browser,
        )
        self.start_browser_button.pack(side="left")
        self.start_local_button = ttk.Button(
            browser_buttons,
            text="Browse locally (no peer)",
            command=self.start_local_browser,
        )
        self.start_local_button.pack(side="left", padx=(8, 0))
        self.stop_browser_button = ttk.Button(
            browser_buttons,
            text="Stop browser",
            command=self.stop_browser,
            state="disabled",
        )
        self.stop_browser_button.pack(side="left", padx=(8, 0))

        ttk.Separator(container).grid(row=4, column=0, sticky="ew", pady=4)
        ttk.Label(container, textvariable=self.status, wraplength=600).grid(
            row=5, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Label(
            container,
            text="Keep both devices on a trusted network. The proxy blocks configured "
            "ad domains; HTTPS stays encrypted and is filtered by hostname.",
            wraplength=600,
        ).grid(row=6, column=0, sticky="w", pady=(8, 0))

    @staticmethod
    def _field(parent, label, variable, row, show=None):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=4)
        ttk.Entry(parent, textvariable=variable, show=show).grid(
            row=row, column=1, sticky="ew", padx=(10, 0), pady=4
        )

    @staticmethod
    def _read_port(value):
        try:
            port = int(value)
        except ValueError as error:
            raise ValueError("Port must be a number from 1 to 65535.") from error
        if not 1 <= port <= 65535:
            raise ValueError("Port must be a number from 1 to 65535.")
        return port

    def start_proxy(self):
        if self.peer_server is not None:
            return
        try:
            port = self._read_port(self.server_port.get().strip())
            host = self.server_host.get().strip()
            if not host:
                raise ValueError("Enter the interface address to bind to.")
            token = secrets.token_urlsafe(32)
            server = PeerProxyServer(
                (host, port), token, logging.getLogger("peer_proxy")
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not start proxy", str(error), parent=self.root)
            return

        self.peer_server = server
        self.server_thread = threading.Thread(
            target=server.serve_forever,
            name="peer-proxy-server",
            daemon=True,
        )
        self.server_thread.start()
        self.peer_token.set(token)
        self.start_server_button.configure(state="disabled")
        self.stop_server_button.configure(state="normal")
        self.status.set(
            "Proxy is running on {}:{}; share the token with your peer.".format(
                host, port
            )
        )

    def stop_proxy(self):
        server = self.peer_server
        if server is None:
            return
        self.peer_server = None
        self.stop_server_button.configure(state="disabled")
        self.status.set("Stopping peer proxy...")

        def stop():
            server.shutdown()
            server.server_close()
            if not self.closing:
                self.root.after(0, self._proxy_stopped)

        threading.Thread(target=stop, name="peer-proxy-stop", daemon=True).start()

    def _proxy_stopped(self):
        self.start_server_button.configure(state="normal")
        self.status.set("Peer proxy stopped.")

    def copy_token(self):
        token = self.peer_token.get()
        if not token:
            self.status.set("Start the proxy before copying its peer token.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(token)
        self.status.set("Peer token copied to the clipboard.")

    def start_browser(self):
        self._start_browser(use_peer=True)

    def start_local_browser(self):
        self._start_browser(use_peer=False)

    def _start_browser(self, use_peer):
        if self.browser_thread is not None and self.browser_thread.is_alive():
            return
        try:
            proxy_address = None
            token = None
            if use_peer:
                host = self.client_host.get().strip()
                if not host:
                    raise ValueError("Enter the peer device's LAN address.")
                port = self._read_port(self.client_port.get().strip())
                token = self.client_token.get().strip()
                if not token:
                    raise ValueError("Enter the peer token.")
                proxy_host = (
                    "[{}]".format(host)
                    if ":" in host and not host.startswith("[")
                    else host
                )
                proxy_address = "{}:{}".format(proxy_host, port)

            url = self.website_url.get().strip()
            parsed_url = urlsplit(url)
            if parsed_url.scheme not in ("http", "https") or not parsed_url.hostname:
                raise ValueError("Enter a complete HTTP or HTTPS website URL.")
        except ValueError as error:
            messagebox.showerror("Check the connection details", str(error), parent=self.root)
            return

        stop_event = threading.Event()
        self.browser_stop_event = stop_event
        self.start_browser_button.configure(state="disabled")
        self.start_local_button.configure(state="disabled")
        self.stop_browser_button.configure(state="normal")
        if use_peer:
            self.status.set("Starting browser through {}...".format(proxy_address))
        else:
            self.status.set("Starting browser locally without a peer...")

        def browse():
            handler = None
            try:
                handler = AdHandler(
                    proxy_server=proxy_address,
                    proxy_token=token,
                    stop_event=stop_event,
                )
                if not stop_event.is_set():
                    if use_peer:
                        message = "Browser is using the peer proxy at {}.".format(
                            proxy_address
                        )
                    else:
                        message = "Browser is running locally without a peer proxy."
                    self._schedule_status(message)
                handler.browse_website(url)
            except Exception as error:
                self._schedule_error("Could not start browser", str(error))
            finally:
                if handler is not None:
                    try:
                        handler.cleanup()
                    except Exception as error:
                        self._schedule_error("Browser cleanup failed", str(error))
                if not self.closing:
                    self.root.after(0, self._browser_stopped)

        self.browser_thread = threading.Thread(
            target=browse, name="peer-proxy-browser", daemon=True
        )
        self.browser_thread.start()

    def stop_browser(self):
        if self.browser_stop_event is not None:
            self.browser_stop_event.set()
            self.stop_browser_button.configure(state="disabled")
            self.status.set("Stopping browser after the current page operation...")

    def _browser_stopped(self):
        self.start_browser_button.configure(state="normal")
        self.start_local_button.configure(state="normal")
        self.stop_browser_button.configure(state="disabled")
        self.status.set("Browser stopped.")
        self.browser_stop_event = None

    def _schedule_status(self, message):
        if not self.closing:
            self.root.after(0, self.status.set, message)

    def _schedule_error(self, title, message):
        if not self.closing:
            self.root.after(
                0, lambda: messagebox.showerror(title, message, parent=self.root)
            )

    def close(self):
        self.closing = True
        if self.browser_stop_event is not None:
            self.browser_stop_event.set()
        if self.peer_server is not None:
            self.peer_server.shutdown()
            self.peer_server.server_close()
            self.peer_server = None
        self.root.destroy()


def main():
    root = tk.Tk()
    AdBlockerFrontend(root)
    root.mainloop()


if __name__ == "__main__":
    main()
