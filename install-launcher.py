"""Register this checkout in the application menu and install the alpaca-os command."""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from alpaca_os.desktop import APP_ID


def exec_arg(value):
    escaped = value.replace("\\", "\\\\")
    for character in ('"', '$', '`'):
        escaped = escaped.replace(character, "\\" + character)
    return '"' + escaped.replace("%", "%%").replace("\\", "\\\\") + '"'


def install():
    checkout = Path(__file__).resolve().parent
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    executable = Path.home() / ".local/bin/alpaca-os"
    if executable.exists() and not executable.is_symlink():
        raise OSError(f"A file already exists at {executable}. Move it before installing the command.")

    desktop = data / "applications" / f"{APP_ID}.desktop"
    icon = data / "icons/hicolor/scalable/apps" / f"{APP_ID}.svg"
    for folder in (desktop.parent, icon.parent, executable.parent):
        folder.mkdir(parents=True, exist_ok=True)

    shutil.copy2(checkout / "alpaca_os/icons" / f"{APP_ID}.svg", icon)
    command = " ".join(exec_arg(str(arg)) for arg in ("/usr/bin/python3", checkout / "launch.py"))
    desktop.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Alpaca OS\n"
        "Comment=Review local repositories, Linux setup, and projects\n"
        f"Exec={command}\n"
        f"Icon={APP_ID}\n"
        "Terminal=false\n"
        "Categories=Development;\n"
        "Keywords=Git;Projects;Linux;Setup;Repositories;\n"
        "StartupNotify=true\n"
        f"StartupWMClass={APP_ID}\n",
        encoding="utf-8",
    )
    with TemporaryDirectory(prefix=".alpaca-os-", dir=executable.parent) as directory:
        temporary = Path(directory) / "alpaca-os"
        temporary.symlink_to(checkout / "launch.py")
        temporary.replace(executable)

    if updater := shutil.which("update-desktop-database"):
        subprocess.run([updater, str(desktop.parent)], check=False, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    if updater := shutil.which("gtk-update-icon-cache"):
        subprocess.run([updater, "--force", "--ignore-theme-index", str(data / "icons/hicolor")],
                       check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("Installed. Search for Alpaca OS in the application menu.")
    print(f"Terminal command installed at {executable}")
    if str(executable.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        print('Add ~/.local/bin to your shell PATH to run alpaca-os from any directory.')


if __name__ == "__main__":
    try:
        install()
    except OSError as error:
        raise SystemExit(f"Installation could not finish: {error}") from error
