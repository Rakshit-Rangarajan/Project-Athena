"""Per-user Jira connection settings and the Windows quick-connect dialog."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.parse import urlsplit


def connection_path():
    return Path(os.environ["LOCALAPPDATA"]) / "Athena Office" / "jira-connection.bin"


def load_connection():
    from msal_extensions import FilePersistenceWithDataProtection

    path = connection_path()
    if not path.is_file():
        return None
    return json.loads(FilePersistenceWithDataProtection(str(path)).load())


def save_connection(kind, url, email, token):
    from msal_extensions import FilePersistenceWithDataProtection

    url, email, token = url.strip().rstrip("/"), email.strip(), token.strip()
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or any(char.isspace() for char in url)
            or "\\" in url):
        raise ValueError("Enter an HTTPS Jira base URL, including its context path if needed.")
    if kind not in ("cloud", "data-center"):
        raise ValueError("Choose a Jira deployment type.")
    if kind == "cloud" and ("@" not in email or any(char.isspace() for char in email)):
        raise ValueError("Enter your Atlassian account email address.")
    if not token:
        raise ValueError("Enter your Jira API token or personal access token.")
    path = connection_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        FilePersistenceWithDataProtection(str(temporary)).save(json.dumps({
            "kind": kind, "url": url, "email": email if kind == "cloud" else "", "token": token,
        }))
        temporary.replace(path)


def run():
    root = tk.Tk()
    root.title("Athena — Jira Quick Connect")
    root.columnconfigure(1, weight=1)
    root.minsize(530, 0)
    deployment = tk.StringVar(value="Jira Cloud")
    url, email, token = (tk.StringVar() for _ in range(3))
    try:
        existing = load_connection()
    except Exception:
        existing = None
        messagebox.showwarning("Jira Quick Connect", "Saved Jira settings could not be opened.", parent=root)

    if existing:
        deployment.set("Jira Cloud" if existing["kind"] == "cloud" else "Jira Data Center")
        url.set(existing["url"])
        email.set(existing["email"])

    ttk.Label(root, text="Jira type").grid(row=0, column=0, sticky="w", padx=12, pady=7)
    ttk.Combobox(root, state="readonly", textvariable=deployment, values=(
        "Jira Cloud", "Jira Data Center",
    )).grid(row=0, column=1, sticky="ew", padx=12)
    for row, (label, value) in enumerate((
        ("Jira base URL", url), ("Email (Jira Cloud)", email), ("API token or PAT", token),
    ), start=1):
        ttk.Label(root, text=label).grid(row=row, column=0, sticky="w", padx=12, pady=7)
        ttk.Entry(root, textvariable=value, show="*" if value is token else "").grid(
            row=row, column=1, sticky="ew", padx=12,
        )

    ttk.Label(root, text="Settings are saved for your Windows account.").grid(
        row=4, column=0, columnspan=2, sticky="w", padx=12, pady=7,
    )

    def save():
        kind = "cloud" if deployment.get() == "Jira Cloud" else "data-center"
        try:
            save_connection(kind, url.get(), email.get(), token.get())
        except ValueError as error:
            messagebox.showerror("Check Jira settings", str(error), parent=root)
            return
        except Exception:
            messagebox.showerror("Jira Quick Connect", "Windows could not save your Jira settings.", parent=root)
            return
        token.set("")
        root.destroy()

    buttons = ttk.Frame(root, padding=12)
    buttons.grid(row=5, column=0, columnspan=2, sticky="e")
    ttk.Button(buttons, text="Close" if existing else "Skip", command=root.destroy).pack(side="left", padx=6)
    ttk.Button(buttons, text="Save Jira settings", command=save).pack(side="left")
    root.mainloop()


if __name__ == "__main__":
    run()
