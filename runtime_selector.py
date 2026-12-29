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
        self.backend_combo.pack(anchor=tk.W)
        self.options = tk.Frame(self, bg=background)
        fields = (
            ("Socket（可选）", self.address, "containerd 服务的连接路径。留空使用默认连接。"),
            ("Namespace（可选）", self.namespace, "镜像和容器所在的命名空间。留空使用默认命名空间。"),
        )
        for row, (label, var, hint) in enumerate(fields):
            LocalizedLabel(self.options, text=label, bg=background).grid(
                row=row * 2, column=0, sticky=tk.W, pady=(5, 0))
            tk.Entry(self.options, textvariable=var, width=25).grid(
                row=row * 2, column=1, sticky=tk.W, padx=(6, 0), pady=(5, 0))
            LocalizedLabel(self.options, text=hint, bg=background, justify=tk.LEFT,
                           wraplength=285).grid(
                row=row * 2 + 1, column=0, columnspan=2, sticky=tk.W)
        self.backend.trace_add("write", self._show_options)

    def _select_backend(self, _event):
        self.backend.set(self.backends[self.backend_combo.current()])

    def _show_options(self, *_):
        self.backend_combo.current(self.backends.index(self.backend.get()))
        if self.backend.get() == "nerdctl":
            self.options.pack(anchor=tk.W)
        else:
            self.options.pack_forget()

    def command(self):
        return container_cli(self.backend.get(), self.address.get(), self.namespace.get())
