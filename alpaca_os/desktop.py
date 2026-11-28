import re
from pathlib import Path

from gi.repository import Gio, GLib

from .inventory import folder_identity

APP_ID = "id.web.alpaca.OS"
BLUR_SCHEMA = "org.gnome.shell.extensions.blur-my-shell.applications"
BLUR_EXTENSION = "blur-my-shell@aunetx"


def trash_repo_folders(folders, completed):
    pending = iter(folders)
    moved = []
    failed = []

    def finished(file, operation, path):
        try:
            if not file.trash_finish(operation):
                raise OSError("Trash is unavailable for this folder.")
        except (GLib.Error, OSError) as error:
            failed.append((path, str(error)))
        else:
            moved.append(path)
        move_next()

    def move_next():
        for path, identity in pending:
            try:
                if folder_identity(path) != identity:
                    raise ValueError("The folder changed since it was checked.")
            except (OSError, ValueError) as error:
                failed.append((path, str(error)))
                continue
            Gio.File.new_for_path(str(path)).trash_async(GLib.PRIORITY_DEFAULT, None, finished, path)
            return
        completed(moved, failed)

    move_next()


def use_solid_theme(settings):
    name = settings.get_property("gtk-theme-name")
    if not name.startswith("MacTahoe-") or name.endswith("-solid"):
        return
    solid = name + "-solid"
    roots = (Path(GLib.get_user_data_dir()) / "themes", Path.home() / ".themes",
             *(Path(path) / "themes" for path in GLib.get_system_data_dirs()))
    if any((root / solid / "gtk-4.0" / "gtk.css").is_file() for root in roots):
        settings.set_property("gtk-theme-name", solid)


def blur_settings():
    default = Gio.SettingsSchemaSource.get_default()
    data_dirs = [GLib.get_user_data_dir(), *GLib.get_system_data_dirs()]
    for data_dir in data_dirs:
        directory = Path(data_dir) / "gnome-shell/extensions" / BLUR_EXTENSION / "schemas"
        if (directory / "gschemas.compiled").is_file():
            source = Gio.SettingsSchemaSource.new_from_directory(str(directory), default, False)
            if schema := source.lookup(BLUR_SCHEMA, False):
                return Gio.Settings.new_full(schema, None, None)
    if default and (schema := default.lookup(BLUR_SCHEMA, True)):
        return Gio.Settings.new_full(schema, None, None)
    return None


def matches_blur_rule(rule):
    by_title = rule.startswith("title:")
    pattern = rule.removeprefix("title:") if by_title else rule
    regex = re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".")
    return re.fullmatch(regex, "Alpaca OS" if by_title else APP_ID, re.IGNORECASE) is not None


def exclude_from_blur(settings):
    blacklist = settings.get_strv("blacklist")
    whitelist = settings.get_strv("whitelist")
    explicit = {APP_ID.casefold(), "title:alpaca os"}
    remaining = [rule for rule in whitelist if rule.casefold() not in explicit]
    changes = {}
    if not any(rule.casefold() == APP_ID.casefold() for rule in blacklist):
        changes["blacklist"] = [*blacklist, APP_ID]
    if remaining != whitelist:
        changes["whitelist"] = remaining
    for key, rules in changes.items():
        if not settings.set_strv(key, rules):
            raise RuntimeError("GNOME did not accept the Blur My Shell setting.")
    Gio.Settings.sync()
    if any(settings.get_strv(key) != rules for key, rules in changes.items()):
        raise RuntimeError("GNOME could not save the Blur My Shell exception. Open Alpaca OS in your desktop session and try again.")
    if not settings.get_boolean("enable-all") and any(matches_blur_rule(rule) for rule in remaining):
        return "A wildcard in the whitelist still matches Alpaca OS. Narrow that rule in Blur My Shell → Applications."
    return "Alpaca OS is excluded from application blur."
