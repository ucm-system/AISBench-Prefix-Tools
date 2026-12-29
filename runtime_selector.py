"""Select the CLI used on an SSH host."""
import shlex
import tkinter as tk
from tkinter import ttk

from i18n import LocalizedLabel


def container_cli(backend, address="", namespace=""):
    if backend == "docker":
        return "docker"
    if backend != "nerdctl":
        raise ValueError(f"Unknown container CLI: {backend}")
    args = ["nerdctl"]
    if address.strip():
        args.extend(["--address", address.strip()])
    if namespace.strip():
        args.extend(["--namespace", namespace.strip()])
    return shlex.join(args)


class RuntimeSelector(tk.Frame):
    def __init__(self, parent, variables, background):
        super().__init__(parent, bg=background)
        self.backend = variables["backend"] = tk.StringVar(value="docker")
        self.address = variables["address"] = tk.StringVar()
        self.namespace = variables["namespace"] = tk.StringVar()
        self.backends = ("docker", "nerdctl")
        self.backend_combo = ttk.Combobox(
            self, state="readonly", values=("Docker", "containerd (nerdctl)"), width=21)
        self.backend_combo.current(0)
        self.backend_combo.bind("<<ComboboxSelected>>", self._select_backend)
        self.backend_combo.pack(side=tk.LEFT)
        self.options = tk.Frame(self, bg=background)
        for label, var in (("Socket（可选）", self.address),
                           ("Namespace（可选）", self.namespace)):
            LocalizedLabel(self.options, text=label, bg=background).pack(side=tk.LEFT, padx=4)
            tk.Entry(self.options, textvariable=var, width=15).pack(side=tk.LEFT)
        LocalizedLabel(self.options, text="使用默认配置时，两项留空即可",
                       bg=background, wraplength=165, justify=tk.LEFT).pack(side=tk.LEFT, padx=(8, 0))
        self.backend.trace_add("write", self._show_options)

    def _select_backend(self, _event):
        self.backend.set(self.backends[self.backend_combo.current()])

    def _show_options(self, *_):
        self.backend_combo.current(self.backends.index(self.backend.get()))
        if self.backend.get() == "nerdctl":
            self.options.pack(side=tk.LEFT)
        else:
            self.options.pack_forget()

    def command(self):
        return container_cli(self.backend.get(), self.address.get(), self.namespace.get())
