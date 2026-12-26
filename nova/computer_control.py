
"""Safe Windows application launcher for NOVA.

Only applications explicitly included in the allowlist can be launched.
Never execute arbitrary model-generated shell commands.
"""

import os
import subprocess
from pathlib import Path


class ComputerController:
    def __init__(self, allowed_apps=None):
        # Example: {"notepad": r"C:\Windows\System32\notepad.exe"}
        self.allowed_apps = allowed_apps or {}

    def open_application(self, app_name):
        """Launch an application by its approved name."""

        name = str(app_name).strip().lower()

        if name not in self.allowed_apps:
            raise PermissionError(
                f"Application '{name}' is not approved by NOVA."
            )

        app_path = Path(self.allowed_apps[name])

        if not app_path.is_file():
            raise FileNotFoundError(
                f"Application not found: {app_path}"
            )

        if app_path.suffix.lower() != ".exe":
            raise ValueError(
                "Only approved Windows executable files can be launched."
            )

        return subprocess.Popen(
            [str(app_path)],
            shell=False,
            cwd=str(app_path.parent)
        )

    def open_document(self, document_path):
        """Open an existing document using its Windows association."""

        path = Path(document_path).expanduser().resolve()

        if not path.is_file():
            raise FileNotFoundError(
                f"Document not found: {path}"
            )

        os.startfile(str(path))
