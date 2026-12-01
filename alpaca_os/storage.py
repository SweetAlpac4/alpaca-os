import json
import os
from copy import deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile

from .themes import DEFAULT_THEME


def data_dir():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "alpaca-os"


DEFAULTS = {
    "inventory": {},
    "repo_labels": {},
    "setup_notes": {},
    "projects": {},
    "sites": {
        "https://alpaca.web.id": {"name": "Portfolio", "project": "", "hosting": ""},
        "https://ref-manager.alpaca.web.id": {"name": "Ref Manager", "project": "", "hosting": ""},
    },
    "github_owner": "",
    "roots": [],
    "compact": False,
    "theme": DEFAULT_THEME,
}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary_path = Path(file.name)
            json.dump(data, file, ensure_ascii=True, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


class Store:
    def __init__(self):
        self.path = data_dir() / "state.json"
        self.data = deepcopy(DEFAULTS)
        if self.path.exists():
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("The saved state must be a JSON object.")
            self.data.update({key: loaded[key] for key in DEFAULTS if key in loaded})

    def update(self, **changes):
        updated = self.data | changes
        write_json(self.path, updated)
        self.data = updated
