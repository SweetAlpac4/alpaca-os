import sys

try:
    from .desktop import APP_ID, blur_settings, exclude_from_blur
    from gi.repository import GLib
except ModuleNotFoundError as error:
    if error.name == "gi":
        raise SystemExit("PyGObject is required. Run with /usr/bin/python3 after installing python3-gi.") from error
    raise

if sys.argv[1:] == ["--exclude-blur"]:
    try:
        settings = blur_settings()
        if settings is None:
            raise RuntimeError("Blur My Shell settings were not found.")
        print(exclude_from_blur(settings))
    except (GLib.Error, RuntimeError) as error:
        raise SystemExit(str(error)) from error
    raise SystemExit(0)

GLib.set_prgname(APP_ID)

from .app import AlpacaOS, Gdk, Gtk

Gtk.init_check()
if Gdk.Display.get_default() is None:
    raise SystemExit("Alpaca OS requires an active Linux desktop session.")

sys.exit(AlpacaOS().run(sys.argv))
