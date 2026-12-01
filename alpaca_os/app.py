import json
import shlex
import threading
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Pango", "1.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from .desktop import APP_ID, blur_settings, exclude_from_blur, trash_repo_folders, use_solid_theme
from .inventory import commit_history, config_files, github_repo, inspect_repo_for_trash, read_config, scan, top_level_repositories
from .setup_categories import CATEGORIES, setup_category
from .storage import Store, write_json
from .themes import DEFAULT_THEME, THEMES, resolve_theme, theme_css


TYPES = ["Unclassified", "My project", "Fork", "Reference", "Experiment"]
STATES = ["Unreviewed", "Active", "Paused", "Finished", "Archived"]
PAGE_SIZE = 50
PAGES = {
    "Overview": "view-grid-symbolic",
    "Projects": "folder-symbolic",
    "Repositories": "folder-documents-symbolic",
    "Setup": "preferences-system-symbolic",
    "Sites": "web-browser-symbolic",
    "Settings": "emblem-system-symbolic",
}
ICON_FILES = {
    "view-grid-symbolic": "SquaresFour",
    "folder-symbolic": "Stack",
    "folder-documents-symbolic": "GitBranch",
    "preferences-system-symbolic": "SlidersHorizontal",
    "web-browser-symbolic": "Globe",
    "emblem-system-symbolic": "GearSix",
    "external-link-symbolic": "ArrowSquareOut",
    "document-open-recent-symbolic": "ClockCounterClockwise",
    "emblem-ok-symbolic": "Check",
    "dialog-information-symbolic": "Info",
    "text-x-generic-symbolic": "FileCode",
    "view-refresh-symbolic": "ArrowsClockwise",
    "list-add-symbolic": "Plus",
    "user-trash-symbolic": "Trash",
    "document-save-symbolic": "FloppyDisk",
    "view-list-symbolic": "List",
    "go-next-symbolic": "CaretRight",
    "document-edit-symbolic": "PencilSimple",
}


def icon_image(name):
    image = Gtk.Image.new_from_file(str(Path(__file__).with_name("icons") / f"{ICON_FILES[name]}.svg"))
    image.set_pixel_size(18)
    return image


def box(vertical=False, spacing=0):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)


def label(value, *classes, wrap=False):
    widget = Gtk.Label(label=str(value), xalign=0, wrap=wrap, selectable=False)
    for css in classes:
        widget.add_css_class(css)
    if not wrap:
        widget.set_ellipsize(Pango.EllipsizeMode.END)
    return widget


def button(title, action, style="quiet", icon=None):
    widget = Gtk.Button()
    content = box(spacing=8)
    if icon:
        content.append(icon_image(icon))
    content.append(label(title))
    widget.set_child(content)
    widget.add_css_class(style)
    if style == "primary":
        widget.add_css_class("suggested-action")
    widget.connect("clicked", lambda _: action())
    return widget


def icon_button(icon, title, action):
    widget = Gtk.Button(child=icon_image(icon))
    widget.add_css_class("flat")
    widget.add_css_class("icon-action")
    widget.set_tooltip_text(title)
    widget.update_property([Gtk.AccessibleProperty.LABEL], [title])
    widget.connect("clicked", lambda _: action())
    return widget


def entry(value="", placeholder=""):
    return Gtk.Entry(text=value, placeholder_text=placeholder, hexpand=True)


def dropdown(options, selected=""):
    widget = Gtk.DropDown.new_from_strings(options)
    if selected in options:
        widget.set_selected(options.index(selected))
    return widget


def chosen(widget):
    return widget.get_selected_item().get_string()


def form_field(container, title, widget):
    container.append(label(title, "record-name"))
    container.append(widget)


def badge(text, warning=False):
    result = label(text, "badge")
    if warning:
        result.add_css_class("warning")
    elif text in {"Active", "Finished", "Clean"}:
        result.add_css_class("success")
    elif text in {"My project", "Fork", "Manual install"}:
        result.add_css_class("info")
    return result


def http_url(value):
    value = value.strip()
    try:
        parsed = urlsplit(value)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password:
            return value
    except ValueError:
        pass
    return ""


def commit_timestamp(repo):
    return datetime.fromisoformat(repo["commit"]).timestamp() if repo["commit"] else 0


class AlpacaOS(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.store = None
        self.window = None
        self.page = "Overview"
        self.dashboard_position = 520
        self.scanning = False
        self.selected = set()
        self.trashed_during_scan = set()
        self.file_dialogs = set()
        self.filters = {
            "Repositories": ["", "All types", "All statuses", False],
            "Projects": ["", "All statuses"],
            "Setup": ["", "All categories", "All sources", False],
        }

    @property
    def data(self):
        return self.store.data

    @property
    def inventory(self):
        return self.data["inventory"]

    def do_activate(self):
        if self.window is not None:
            self.window.present()
            return
        settings = Gtk.Settings.get_default()
        use_solid_theme(settings)
        self.theme_provider = Gtk.CssProvider()
        self.apply_theme(DEFAULT_THEME)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), self.theme_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1
        )
        Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(str(Path(__file__).with_name("icons")))
        Gtk.Window.set_default_icon_name(APP_ID)
        self.window = Gtk.ApplicationWindow(application=self, title="Alpaca OS", default_width=1180, default_height=790)
        self.style_window(self.window)
        self.window.set_size_request(850, 500)

        titlebar = Gtk.HeaderBar()
        titlebar.add_css_class("workspace-titlebar")
        self.title_label = label("alpaca / overview", "window-title")
        titlebar.set_title_widget(self.title_label)
        self.window.set_titlebar(titlebar)
        try:
            self.store = Store()
        except (OSError, ValueError) as error:
            self.window.set_child(label(f"Could not open local data.\n\n{error}", wrap=True))
            self.window.present()
            return
        self.window.add_css_class("compact" if self.data["compact"] else "comfortable")
        self.apply_theme(resolve_theme(self.data["theme"]))

        overlay = Gtk.Overlay()
        self.window.set_child(overlay)
        layout = box()
        layout.add_css_class("workspace-layout")
        overlay.set_child(layout)
        self.notice_timeout = None
        self.notice = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
                                   halign=Gtk.Align.END, valign=Gtk.Align.END)
        self.notice.set_margin_end(24)
        self.notice.set_margin_bottom(20)
        toast = box(spacing=9)
        toast.add_css_class("save-notice")
        toast.append(icon_image("emblem-ok-symbolic"))
        toast.append(label("Saved on this device"))
        self.notice.set_child(toast)
        overlay.add_overlay(self.notice)
        sidebar = box(True)
        sidebar.add_css_class("sidebar")
        sidebar.set_size_request(58, -1)
        layout.append(sidebar)
        mark = Gtk.Image.new_from_file(str(Path(__file__).with_name("icons") / f"{APP_ID}.svg"))
        mark.set_pixel_size(30)
        mark.set_margin_bottom(12)
        mark.set_tooltip_text("Alpaca OS")
        sidebar.append(mark)

        self.nav = {}
        for title, icon in PAGES.items():
            if title == "Settings":
                sidebar.append(Gtk.Box(vexpand=True, height_request=12))
            self.nav[title] = icon_button(icon, title, lambda title=title: self.navigate(title))
            self.nav[title].add_css_class("navigation")
            sidebar.append(self.nav[title])

        workspace = box(True)
        workspace.set_hexpand(True)
        layout.append(workspace)
        toolbar = box(spacing=6)
        density = Gtk.ToggleButton(active=self.data["compact"], child=icon_image("view-list-symbolic"))
        density.add_css_class("icon-action")
        density.set_tooltip_text("Extra compact rows")
        density.update_property([Gtk.AccessibleProperty.LABEL], ["Extra compact rows"])

        def toggle_density(widget):
            compact = widget.get_active()
            if not self.save(compact=compact):
                widget.handler_block(density_handler)
                widget.set_active(not compact)
                widget.handler_unblock(density_handler)
                return
            if compact:
                self.window.add_css_class("compact")
            else:
                self.window.remove_css_class("compact")

        density_handler = density.connect("toggled", toggle_density)
        toolbar.append(density)
        self.scan_spinner = Gtk.Spinner(visible=False)
        toolbar.append(self.scan_spinner)
        self.scan_label = label("", "scan-status", "muted", "small")
        self.scan_label.set_max_width_chars(27)
        toolbar.append(self.scan_label)
        self.scan_button = icon_button("view-refresh-symbolic", "Scan device", self.start_scan)
        toolbar.append(self.scan_button)
        titlebar.pack_end(toolbar)

        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        workspace.append(self.scroller)
        for index, page in enumerate(PAGES, 1):
            action = Gio.SimpleAction.new(f"page-{index}", None)
            action.connect("activate", lambda _action, _parameter, page=page: self.navigate(page))
            self.add_action(action)
            self.set_accels_for_action(f"app.page-{index}", [f"<Control>{index}"])
            self.nav[page].set_tooltip_text(f"{page} · Ctrl+{index}")
        search_action = Gio.SimpleAction.new("focus-search", None)
        search_action.connect("activate", lambda *_: self.search_entry.grab_focus() if self.search_entry else None)
        self.add_action(search_action)
        self.set_accels_for_action("app.focus-search", ["<Control>f"])
        self.navigate("Overview")
        self.start_scan()
        self.window.present()

    def style_window(self, window):
        window.add_css_class("alpaca-window")

    def apply_theme(self, theme):
        _, dark, _ = THEMES[theme]
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", dark)
        self.theme_provider.load_from_data(theme_css(theme))

    def save(self, **changes):
        try:
            self.store.update(**changes)
        except OSError as error:
            self.message("Could not save changes", str(error))
            return False
        if set(changes) - {"inventory"} and hasattr(self, "notice"):
            if self.notice_timeout is not None:
                GLib.source_remove(self.notice_timeout)
            self.notice.set_reveal_child(True)

            def hide_notice():
                self.notice.set_reveal_child(False)
                self.notice_timeout = None
                return GLib.SOURCE_REMOVE

            self.notice_timeout = GLib.timeout_add(2200, hide_notice)
        return True

    def navigate(self, page):
        self.page = page
        self.title_label.set_text(f"alpaca / {page.lower()}")
        for name, widget in self.nav.items():
            if name == page:
                widget.add_css_class("active")
            else:
                widget.remove_css_class("active")
        self.render()
        self.scroller.get_vadjustment().set_value(0)

    def render(self):
        if not self.scanning:
            date = self.inventory.get("scanned_at")
            self.progress("Scanned " + datetime.fromisoformat(date).strftime("%d %b, %H:%M") if date else "")
        self.search_entry = None
        self.content = box(True, 16)
        self.content.add_css_class("content")
        frame = Adw.Clamp(maximum_size=1240, tightening_threshold=1100)
        frame.set_child(self.content)
        self.scroller.set_child(frame)
        {
            "Overview": self.overview,
            "Repositories": self.repositories,
            "Projects": self.projects,
            "Setup": self.setup,
            "Sites": self.sites,
            "Settings": self.settings,
        }[self.page]()

    def heading(self, title, subtitle="", action=None):
        row = box(spacing=12)
        text = box(True, 4)
        text.set_hexpand(True)
        text.append(label(title, "page-title"))
        if subtitle:
            text.append(label(subtitle, "muted", wrap=True))
        row.append(text)
        if action:
            action.set_valign(Gtk.Align.CENTER)
            row.append(action)
        self.content.append(row)

    def panel(self):
        result = box(True, 4)
        result.add_css_class("panel")
        return result

    def row(self, target, title, detail="", *, tags=(), action=None, select=None, icon=None):
        row = box(spacing=10)
        row.add_css_class("record")
        if select is not None:
            row.append(select)
            def reflect_selection(check):
                if check.get_active():
                    row.add_css_class("selected")
                else:
                    row.remove_css_class("selected")
            reflect_selection(select)
            select.connect("toggled", reflect_selection)
        if icon:
            glyph = icon_image(icon)
            glyph.add_css_class("record-icon")
            glyph.set_valign(Gtk.Align.CENTER)
            row.append(glyph)
        text = box(True, 4)
        text.set_hexpand(True)
        name = label(title, "record-name")
        name.set_tooltip_text(title)
        if select is not None or isinstance(action, Gtk.Button):
            title = Gtk.Button(child=name, hexpand=True, halign=Gtk.Align.FILL)
            title.add_css_class("row-title")
            title.set_tooltip_text("Toggle selection" if select is not None else "Open details")
            title.connect("clicked", lambda _: select.set_active(not select.get_active())
                          if select is not None else action.emit("clicked"))
            text.append(title)
        else:
            text.append(name)
        if detail:
            subtitle = label(detail, "muted", "small")
            subtitle.set_tooltip_text(detail)
            text.append(subtitle)
        row.append(text)
        for value, warning in tags:
            widget = badge(value, warning)
            widget.set_valign(Gtk.Align.CENTER)
            row.append(widget)
        if action is not None:
            action.set_valign(Gtk.Align.CENTER)
            row.append(action)
        target.append(row)

    def empty(self, target, text):
        target.append(label(text, "muted", wrap=True))

    def start_scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.scan_button.set_sensitive(False)
        self.scan_spinner.set_visible(True)
        self.scan_spinner.start()
        self.progress("Starting scan…")
        roots = [Path(path) for path in self.data["roots"]] or [Path.home()]

        def worker():
            try:
                result = scan(roots, lambda status: GLib.idle_add(self.progress, status))
            except Exception as error:
                GLib.idle_add(self.scan_failed, str(error))
                return
            GLib.idle_add(self.scan_finished, result)

        threading.Thread(target=worker, daemon=True).start()

    def progress(self, status):
        self.scan_label.set_text(status)
        self.scan_label.set_tooltip_text(status)
        return GLib.SOURCE_REMOVE

    def scan_finished(self, inventory):
        self.scanning = False
        self.scan_button.set_sensitive(True)
        self.scan_spinner.stop()
        self.scan_spinner.set_visible(False)
        if self.trashed_during_scan:
            inventory["repos"] = [repo for repo in inventory["repos"] if not any(
                Path(repo["path"]).is_relative_to(path) for path in self.trashed_during_scan
            )]
            self.trashed_during_scan.clear()
        self.save(inventory=inventory)
        self.render()
        return GLib.SOURCE_REMOVE

    def scan_failed(self, error):
        self.scanning = False
        self.trashed_during_scan.clear()
        self.scan_button.set_sensitive(True)
        self.scan_spinner.stop()
        self.scan_spinner.set_visible(False)
        self.progress("Scan failed")
        self.message("Scan failed", error)
        return GLib.SOURCE_REMOVE

    def repo_label(self, repo):
        key = repo["path"]
        if key in self.data["repo_labels"]:
            return self.data["repo_labels"][key]
        owner = (self.data["github_owner"] or self.inventory.get("detected_github_owner", "")).casefold()
        kind = "Unclassified"
        if owner and repo["github"].startswith(owner + "/"):
            kind = "Fork" if repo.get("fork_hint") else "My project"
        elif repo.get("local_project_hint"):
            kind = "My project"
        return {"type": kind, "status": "Unreviewed"}

    def project_groups(self):
        groups = {key: {**value, "clones": []} for key, value in self.data["projects"].items()}
        linked = {path: key for key, project in groups.items() for path in project.get("local_paths", [])}
        for repo in self.inventory.get("repos", []):
            key = linked.get(repo["path"]) or repo["github"] or repo["path"]
            if key not in groups and self.repo_label(repo)["type"] != "My project":
                continue
            groups.setdefault(key, {
                "name": key.split("/")[-1], "github": repo["github"],
                "status": self.repo_label(repo)["status"], "progress": "", "next": "",
                "clones": [],
            })
        for repo in self.inventory.get("repos", []):
            key = linked.get(repo["path"]) or repo["github"] or repo["path"]
            if key in groups:
                groups[key]["clones"].append(repo)
        return groups

    def setup_items(self):
        items = {item["id"]: item for item in self.inventory.get("setup", [])}
        for key, note in self.data["setup_notes"].items():
            if key not in items and note.get("name") and note.get("kind"):
                items[key] = {"id": key, "name": note["name"], "kind": note["kind"], "path": "", "manual": False,
                              "category": note.get("category")}
        return list(items.values())

    def overview(self):
        alert = None
        if errors := self.inventory.get("errors"):
            alert = button(f"{len(errors)} skipped folders", lambda: self.navigate("Settings"),
                           "scan-alert", "dialog-information-symbolic")
            alert.set_tooltip_text("View folders the scanner could not read")
        self.heading("Overview", self.inventory.get("os", "Linux"), alert)
        repos = self.inventory.get("repos", [])
        projects = self.project_groups()
        setup = self.setup_items()
        stats = Gtk.Box(homogeneous=True, spacing=4)
        stats.add_css_class("overview-stats")
        for page, count, description in (
            ("Repositories", len(repos), "Local repositories"),
            ("Projects", len(projects), "Tracked projects"),
            ("Setup", len(setup), "Setup items"),
            ("Sites", len(self.data["sites"]), "Managed sites"),
        ):
            body = box(spacing=10)
            body.set_hexpand(True)
            caption = box(spacing=6)
            caption.append(icon_image(PAGES[page]))
            caption.append(label(description, "stat-caption"))
            caption.set_hexpand(True)
            body.append(caption)
            body.append(label(f"{count:,}", "stat-number"))
            tile = Gtk.Button(child=body)
            tile.add_css_class("metric")
            tile.connect("clicked", lambda _, page=page: self.navigate(page))
            stats.append(tile)
        self.content.append(stats)
        self.content.append(self.activity_panel(repos))

        columns = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        columns.set_wide_handle(True)
        columns.set_position(self.dashboard_position)
        columns.connect("notify::position", lambda widget, _: setattr(self, "dashboard_position", widget.get_position()))
        main = box(True, 16)
        main.set_hexpand(True)
        side = box(True, 16)
        side.set_size_request(320, -1)
        columns.set_start_child(main)
        columns.set_end_child(side)
        columns.set_resize_start_child(True)
        columns.set_resize_end_child(True)
        columns.set_shrink_start_child(False)
        columns.set_shrink_end_child(False)
        self.content.append(columns)


        pending = sorted((repo for repo in repos if self.repo_label(repo)["status"] == "Unreviewed"),
                         key=lambda repo: repo["commit"], reverse=True)
        reviews = self.panel()
        self.panel_heading(reviews, "Review queue", f"{len(pending)} unreviewed" if pending else "")
        if not pending:
            self.empty(reviews, "Waiting for the first scan…" if not self.inventory else "You’re caught up on repo reviews.")
        for repo in pending[:6]:
            self.row(reviews, repo["name"], self.short_path(repo["path"]),
                     icon="folder-symbolic", tags=(("Changes", True),) if repo["dirty"] else (),
                     action=icon_button("go-next-symbolic", f"Review {repo['name']}", lambda repo=repo: self.edit_repos([repo])))
        if pending:
            view_all = button("View review queue", self.review_queue, "text-action", "view-list-symbolic")
            view_all.set_halign(Gtk.Align.START)
            reviews.append(view_all)
        main.append(reviews)

        active = self.panel()
        self.panel_heading(active, "Active projects",
                           action=icon_button("go-next-symbolic", "Open projects", lambda: self.navigate("Projects")))
        ongoing = [(key, project) for key, project in projects.items() if project["status"] == "Active"]
        if not ongoing:
            self.empty(active, "Mark a project Active to see it here.")
        for key, project in ongoing[:4]:
            latest = max(project["clones"], key=commit_timestamp, default={})
            self.row(active, project["name"], project["next"] or project["progress"] or latest.get("commit_subject", ""),
                     icon="folder-documents-symbolic",
                     action=icon_button("go-next-symbolic", f"Open {project['name']}",
                                        lambda key=key, project=project: self.edit_project(key, project)))
        main.append(active)

        highlights = self.panel()
        self.panel_heading(highlights, "Configuration",
                           action=icon_button("go-next-symbolic", "Open setup", lambda: self.navigate("Setup")))
        personal = [item for item in setup if item["path"] and item["kind"] not in {"Script", "User service"}]
        personal.sort(key=lambda item: (item["name"].casefold() != "fastfetch", item["kind"] != "Dotfile", item["name"].casefold()))
        if not personal:
            self.empty(highlights, "Discovered config and dotfiles will appear here.")
        for item in personal[:3]:
            self.row(highlights, item["name"], self.short_path(item["path"]), icon="text-x-generic-symbolic",
                     action=icon_button("go-next-symbolic", f"Open {item['name']}", lambda item=item: self.edit_setup(item)))
        side.append(highlights)

        sites = self.panel()
        self.panel_heading(sites, "Sites")
        for url, site in list(self.data["sites"].items())[:4]:
            self.row(sites, site["name"], urlsplit(url).netloc, icon="web-browser-symbolic",
                     action=icon_button("external-link-symbolic", f"Open {site['name']} in browser", lambda url=url: self.open_url(url)))
        side.append(sites)

    def activity_panel(self, repos):
        activity = self.panel()
        activity.add_css_class("activity-panel")
        dirty = sum(repo["dirty"] is True for repo in repos)
        changes = button(f"{dirty} with changes", self.changed_repositories, "changes-link",
                         "document-edit-symbolic")
        changes.set_sensitive(bool(dirty))
        self.panel_heading(activity, "Git activity", action=changes)
        if not self.inventory:
            self.empty(activity, "Waiting for the first repository scan…")
            return activity

        history = self.inventory.get("git_activity")
        if history is None or "year" not in history:
            self.empty(activity, "Scan device to load this year's commit activity.")
            return activity
        today = date.fromisoformat(history["through"])
        year = history["year"]
        first_day = date(year, 1, 1)
        last_day = date(year, 12, 31)
        start = first_day - timedelta(days=first_day.weekday())
        weeks = ((last_day - start).days // 7) + 1
        days = history["days"]
        grid = Gtk.Grid(column_spacing=3, row_spacing=3, halign=Gtk.Align.CENTER)
        for weekday, title in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
            grid.attach(label(title, "small", "muted"), 0, weekday + 1, 1, 1)
        for week in range(weeks):
            monday = start + timedelta(days=week * 7)
            for weekday in range(7):
                day = monday + timedelta(days=weekday)
                if day.year != year:
                    continue
                if day.day == 1:
                    grid.attach(label(day.strftime("%b"), "small", "muted"), week + 1, 0, 3, 1)
                count = days.get(day.isoformat(), 0)
                cell = Gtk.Box(width_request=8, height_request=8)
                cell.add_css_class("heat-cell")
                level = 0 if not count else 1 if count < 3 else 2 if count < 6 else 3 if count < 10 else 4
                cell.add_css_class(f"heat-{level}")
                if day > today:
                    cell.add_css_class("heat-future")
                cell.set_tooltip_text(f"{day:%a, %d %b %Y} · {count} commits" if day <= today else f"{day:%d %b %Y} · After scan date")
                grid.attach(cell, week + 1, weekday + 1, 1, 1)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                   vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        scroll.set_child(grid)
        activity.append(scroll)
        footer = box(spacing=8)
        footer.append(label(f"{sum(days.values()):,} local commits in {year}", "small", "muted"))
        footer.append(Gtk.Box(hexpand=True))
        footer.append(label("Less", "small", "muted"))
        for level in range(5):
            cell = Gtk.Box(width_request=8, height_request=8, valign=Gtk.Align.CENTER)
            cell.add_css_class("heat-cell")
            cell.add_css_class(f"heat-{level}")
            footer.append(cell)
        footer.append(label("More", "small", "muted"))
        activity.append(footer)
        if history["unavailable"]:
            activity.append(label(f"{history['unavailable']} repos unavailable during scan", "small", "muted"))
        return activity

    def panel_heading(self, panel, title, detail="", action=None):
        header = box(spacing=8)
        header.add_css_class("panel-heading")
        heading = label(title, "section-title")
        heading.set_hexpand(True)
        header.append(heading)
        if detail:
            header.append(label(detail, "muted", "small"))
        if action is not None:
            header.append(action)
        panel.append(header)

    def review_queue(self):
        self.filters["Repositories"] = ["", "All types", "Unreviewed", False]
        self.navigate("Repositories")

    def changed_repositories(self):
        self.filters["Repositories"] = ["", "All types", "All statuses", True]
        self.navigate("Repositories")

    @staticmethod
    def short_path(path):
        home = str(Path.home())
        return "~" + path[len(home):] if path.startswith(home + "/") else path

    def filter_bar(self, page, options, refresh, extra=None):
        values = self.filters[page]
        bar = box(True, spacing=9)
        self.content.append(bar)
        query = Gtk.SearchEntry(hexpand=True, placeholder_text="Search…", text=values[0])
        self.search_entry = query
        query.set_tooltip_text("Search · Ctrl+F")
        bar.append(query)

        def update(index, value):
            values[index] = value
            refresh()

        query.connect("search-changed", lambda field: update(0, field.get_text()))
        choices_row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=7,
                                  max_children_per_line=5)
        choices_row.add_css_class("filter-options")
        bar.append(choices_row)
        for index, choices in enumerate(options, 1):
            selector = dropdown(choices, values[index])
            selector.connect("notify::selected", lambda field, _, index=index: update(index, chosen(field)))
            choices_row.append(selector)
        if extra is not None:
            toggle = Gtk.CheckButton(label=extra, active=values[-1])
            toggle.connect("toggled", lambda field: update(len(values) - 1, field.get_active()))
            choices_row.append(toggle)
        return bar

    def result_list(self, get_results, render_row, empty, group_by=None):
        panel = self.panel()
        self.content.append(panel)

        def refresh(limit=PAGE_SIZE):
            while first := panel.get_first_child():
                panel.remove(first)
            rows = get_results()
            if not rows:
                self.empty(panel, empty)
                return
            panel.append(label(f"{len(rows):,} results", "muted", "small"))
            counts = Counter(map(group_by, rows)) if group_by else {}
            previous = None
            for item in rows[:limit]:
                if group_by and (group := group_by(item)) != previous:
                    panel.append(label(f"{group} · {counts[group]:,}", "setup-group"))
                    previous = group
                render_row(panel, item)
            if limit < len(rows):
                panel.append(button(f"Show {min(PAGE_SIZE, len(rows) - limit)} more", lambda: refresh(limit + PAGE_SIZE)))

        return refresh

    def repositories(self):
        self.heading("Local repositories", "Review clones, working-tree changes, and repo tags.")
        repos = self.inventory.get("repos", [])
        values = self.filters["Repositories"]

        def filtered():
            query, kind, status, dirty_only = values
            return [
                repo for repo in sorted(repos, key=lambda row: row["commit"], reverse=True)
                if (query.casefold() in " ".join([repo["path"], repo["github"], repo["branch"]]).casefold())
                and (kind == "All types" or self.repo_label(repo)["type"] == kind)
                and (status == "All statuses" or self.repo_label(repo)["status"] == status)
                and (not dirty_only or repo["dirty"] is True)
            ]

        def sync_selection():
            selection_bar.set_visible(bool(self.selected))
            selection_count.set_text(f"{len(self.selected)} selected")

        def selected_repos():
            return [repo for repo in repos if repo["path"] in self.selected]

        def clear_selection():
            self.selected.clear()
            sync_selection()
            refresh()

        def toggle(check, path):
            if check.get_active():
                self.selected.add(path)
            else:
                self.selected.discard(path)
            sync_selection()

        def render_row(target, repo):
            tags = self.repo_label(repo)
            working = "Changes" if repo["dirty"] else "Clean" if repo["dirty"] is False else "Status unavailable"
            check = Gtk.CheckButton(active=repo["path"] in self.selected)
            check.set_tooltip_text(f"Select {repo['name']}")
            check.connect("toggled", toggle, repo["path"])
            detail = " · ".join(filter(None, [
                self.short_path(repo["path"]), repo["github"], repo["branch"], repo["commit"][:10], working,
            ]))
            self.row(target, repo["name"], detail,
                     tags=((tags["type"], False), (tags["status"], tags["status"] == "Unreviewed")),
                     action=button("Details", lambda: self.edit_repos([repo])), select=check)

        self.filter_bar("Repositories", [["All types", *TYPES], ["All statuses", *STATES]],
                        lambda: refresh(), "Changes only")
        self.selected.intersection_update(repo["path"] for repo in repos)
        selection_bar = box(spacing=8)
        selection_bar.add_css_class("selection-bar")
        selection_count = label("", "record-name")
        selection_count.set_hexpand(True)
        selection_bar.append(selection_count)
        selection_bar.append(button("Clear", clear_selection))
        selection_bar.append(button("Tag selected", lambda: self.edit_repos(selected_repos())))
        selection_bar.append(button("Move selected to Trash…", lambda: self.confirm_repo_trash(selected_repos()),
                                    icon="user-trash-symbolic"))
        self.content.append(selection_bar)
        sync_selection()
        refresh = self.result_list(filtered, render_row, "No repositories match these filters.")
        refresh()

    def edit_repos(self, repos):
        if not repos:
            return
        single = len(repos) == 1
        source = self.repo_label(repos[0]) if single else {}
        dialog, form = self.dialog(repos[0]["name"] if single else f"Tag {len(repos)} repositories")
        if single:
            repo = repos[0]
            form.append(label(repo["path"], "muted", wrap=True))
            detail = " · ".join(filter(None, [
                repo["branch"], repo["commit"] or "No commit",
                "Changes present" if repo["dirty"] else "Clean" if repo["dirty"] is False else "Status unavailable",
                "Remotes: " + ", ".join(repo["remotes"]) if repo["remotes"] else "No remote",
            ]))
            form.append(label(detail, "small", "muted", wrap=True))
            if repo["github"]:
                form.append(button("Open on GitHub", lambda: self.open_url(f"https://github.com/{repo['github']}")))
        unchanged = [] if single else ["Keep current"]
        kind = dropdown(unchanged + TYPES, source.get("type", ""))
        status = dropdown(unchanged + STATES, source.get("status", ""))
        form_field(form, "Type", kind)
        form_field(form, "Status", status)
        if single:
            trash = button("Move folder to Trash…", lambda: self.confirm_repo_trash([repo], dialog),
                           icon="user-trash-symbolic")
            trash.set_halign(Gtk.Align.START)
            form.append(trash)

        def save():
            labels = dict(self.data["repo_labels"])
            for repo in repos:
                updated = dict(self.repo_label(repo))
                if chosen(kind) != "Keep current":
                    updated["type"] = chosen(kind)
                if chosen(status) != "Keep current":
                    updated["status"] = chosen(status)
                labels[repo["path"]] = updated
            if self.save(repo_labels=labels):
                self.selected.difference_update(repo["path"] for repo in repos)
                self.render()
                return True
            return False

        self.show_form(dialog, save)

    def confirm_repo_trash(self, repos, parent=None):
        if not repos:
            return
        roots = top_level_repositories(repos)
        dialog, form = self.dialog("Move local repositories to Trash", parent)
        checking = label(f"Checking {len(roots)} folder(s) for local Git changes…", "muted", wrap=True)
        form.append(checking)
        cancel = dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        confirm = dialog.add_button("Move to Trash", Gtk.ResponseType.ACCEPT)
        confirm.add_css_class("destructive-action")
        confirm.set_sensitive(False)
        approved = []
        skipped = []
        stop_checking = threading.Event()
        moving = False

        def show_path(path, detail):
            path_text = label(path, "record-name", wrap=True)
            path_text.set_selectable(True)
            form.append(path_text)
            if detail:
                form.append(label(detail, "muted", "small", wrap=True))

        def checked(reports, blocked):
            if not dialog.get_visible():
                return GLib.SOURCE_REMOVE
            checking.set_text("The entire contents of each listed folder go to Trash, including ignored files.")
            inventory_paths = [Path(repo["path"]) for repo in self.inventory.get("repos", [])]
            for path, identity, github, warnings in reports:
                approved.append((path, identity))
                nested = sum(item != path and item.is_relative_to(path) for item in inventory_paths)
                if nested:
                    warnings = [*warnings, f"{nested} nested Git repo(s) will move with this folder."]
                details = ([f"GitHub · {github}"] if github else []) + warnings
                show_path(path, "\n".join(details))
            for path, error in blocked:
                skipped.append(path)
                show_path(path, f"Skipped · {error}")
            if approved:
                form.append(label("Git history was checked against cached references. Verify any work you still need on GitHub.",
                                  "muted", "small", wrap=True))
                confirm.set_label(f"Move {len(approved)} to Trash")
                confirm.set_sensitive(True)
            else:
                checking.set_text("None of these folders passed the checks.")
            return GLib.SOURCE_REMOVE

        def inspect():
            reports = []
            blocked = []
            for repo in roots:
                if stop_checking.is_set():
                    return
                try:
                    reports.append(inspect_repo_for_trash(repo))
                except (OSError, ValueError) as error:
                    blocked.append((repo["path"], str(error)))
            GLib.idle_add(checked, reports, blocked)

        def responded(window, response):
            nonlocal moving
            if moving:
                return
            if response != Gtk.ResponseType.ACCEPT:
                stop_checking.set()
                window.destroy()
                return
            if not approved:
                return
            paths = [path for path, _ in approved]
            projects = self.projects_to_keep(paths)
            if projects != self.data["projects"] and not self.save(projects=projects):
                return
            moving = True
            cancel.set_sensitive(False)
            confirm.set_sensitive(False)
            window.set_deletable(False)
            checking.set_text(f"Moving {len(approved)} folder(s) to Trash…")

            def completed(moved, failed):
                window.destroy()
                if moved and parent is not None:
                    parent.destroy()
                if moved:
                    self.remove_trashed_from_inventory(moved)
                count = f"{len(moved)} folder(s) moved to Trash."
                if skipped:
                    count += f" {len(skipped)} skipped before moving."
                if failed:
                    summary = "\n".join(f"{path} · {error}" for path, error in failed)
                    self.message("Trash results", f"{count}\n\n{len(failed)} could not be moved:\n{summary}",
                                 parent if not moved else None)
                else:
                    self.message("Moved to Trash", f"{count} Empty Trash to reclaim the storage.")

            trash_repo_folders(approved, completed)

        dialog.connect("response", responded)
        dialog.present()
        threading.Thread(target=inspect, daemon=True).start()

    def projects_to_keep(self, paths):
        projects = dict(self.data["projects"])
        for key, project in self.project_groups().items():
            if key not in projects and project["github"] and any(
                Path(clone["path"]).is_relative_to(path) for clone in project["clones"] for path in paths
            ):
                projects[key] = {field: value for field, value in project.items() if field != "clones"}
        return projects

    def remove_trashed_from_inventory(self, paths):
        if self.scanning:
            self.trashed_during_scan.update(paths)
        remaining = [repo for repo in self.inventory.get("repos", []) if not any(
            Path(repo["path"]).is_relative_to(path) for path in paths
        )]
        inventory = self.inventory | {"repos": remaining}
        if not self.save(inventory=inventory):
            self.store.data["inventory"] = inventory
        self.selected.intersection_update(repo["path"] for repo in remaining)
        self.render()

    def projects(self):
        account = self.data["github_owner"] or self.inventory.get("detected_github_owner")
        subtitle = f"Matching local GitHub remotes to {account} · newest commits first" if account else (
            "Projects are matched from local Git history and your GitHub account in Settings."
        )
        self.heading("Projects", subtitle,
                     button("Add project", lambda: self.edit_project(), "primary", "list-add-symbolic"))
        projects = self.project_groups()
        latest = {key: max(project["clones"], key=commit_timestamp, default=None) for key, project in projects.items()}
        ordered = sorted(projects.items(), key=lambda pair: (-commit_timestamp(latest[pair[0]]) if latest[pair[0]] else 0,
                                                             pair[1]["name"].casefold()))
        values = self.filters["Projects"]

        def filtered():
            query, status = values
            return [
                (key, project) for key, project in ordered
                if query.casefold() in " ".join([project["name"], project["github"], project["next"],
                                                 (latest[key] or {}).get("commit_subject", "")]).casefold()
                and (status == "All statuses" or project["status"] == status)
            ]

        def render_row(target, item):
            key, project = item
            sites = [urlsplit(url).netloc for url, site in self.data["sites"].items() if self.related_project(url, site) == key]
            recent = latest[key] or {}
            date = datetime.fromtimestamp(commit_timestamp(recent)).strftime("%d %b") if recent.get("commit") else ""
            detail = " · ".join(filter(None, [date, recent.get("commit_subject"), project["next"],
                                               project["github"], ", ".join(sites)]))
            actions = box(spacing=5)
            if project["clones"]:
                actions.append(button("Git log", lambda: self.show_project_history(project), icon="document-open-recent-symbolic"))
            actions.append(button("Details", lambda: self.edit_project(key, project)))
            self.row(target, project["name"], detail, tags=((project["status"], False),),
                     action=actions)

        self.filter_bar("Projects", [["All statuses", *STATES]], lambda: refresh())
        refresh = self.result_list(filtered, render_row, "Tag a local repo My project or add a project directly.")
        refresh()

    def show_project_history(self, project, parent=None):
        dialog, form = self.dialog(f"Git log · {project['name']}", parent)
        dialog.set_default_size(680, 520)
        clones = sorted(project["clones"], key=commit_timestamp, reverse=True)
        locations = [self.short_path(clone["path"]) for clone in clones]
        picker = dropdown(locations)
        if len(clones) > 1:
            form_field(form, "Local checkout", picker)
        else:
            form.append(label(locations[0], "muted", wrap=True))
        branches = Gtk.CheckButton(label="All local branches")
        form.append(branches)
        log = box(True, 0)
        form.append(log)
        request = 0

        def refresh():
            nonlocal request
            request += 1
            current_request = request
            clone = clones[picker.get_selected()]
            include_branches = branches.get_active()
            while child := log.get_first_child():
                log.remove(child)
            status = label("Reading local commits…", "muted")
            log.append(status)

            def loaded(commits):
                if request != current_request or not dialog.get_visible():
                    return GLib.SOURCE_REMOVE
                if commits is None:
                    status.set_text("Git history is unavailable." if clone["commit"] else "No commits found in this checkout yet.")
                    return GLib.SOURCE_REMOVE
                status.set_text(f"Latest {len(commits)} commits · {'All local branches' if include_branches else 'Current HEAD'}")
                for commit in commits:
                    date = datetime.fromisoformat(commit["date"]).astimezone().strftime("%d %b %Y, %H:%M")
                    self.row(log, commit["subject"] or "(No commit subject)",
                             f"{commit['author']} · {date}", tags=((commit["hash"][:9], False),))
                return GLib.SOURCE_REMOVE

            def load():
                commits = commit_history(Path(clone["path"]), all_branches=include_branches)
                GLib.idle_add(loaded, commits)

            threading.Thread(target=load, daemon=True).start()

        picker.connect("notify::selected", lambda *_: refresh())
        branches.connect("toggled", lambda _: refresh())
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda window, _: window.destroy())
        dialog.present()
        refresh()

    def edit_project(self, key="", project=None):
        project = project or {}
        dialog, form = self.dialog("Project details" if key else "Add project")
        name = entry(project.get("name", ""), "Project name")
        github = entry("https://github.com/" + project["github"] if project.get("github") else "", "https://github.com/owner/repo")
        status = dropdown(STATES, project.get("status", ""))
        progress = entry(project.get("progress", ""), "What changed recently?")
        next_step = entry(project.get("next", ""), "What will you do next?")
        for title, field in (("Name", name), ("GitHub repository", github), ("Status", status),
                             ("Latest progress", progress), ("Next step", next_step)):
            form_field(form, title, field)
        for clone in project.get("clones", []):
            form.append(label(self.short_path(clone["path"]), "muted", "small", wrap=True))
        if project.get("clones"):
            form.append(button("View local Git log", lambda: self.show_project_history(project, dialog),
                               icon="document-open-recent-symbolic"))
        if project.get("github"):
            form.append(button("Open on GitHub", lambda: self.open_url("https://github.com/" + project["github"])))
        for url, site in self.data["sites"].items():
            if key and self.related_project(url, site) == key:
                form.append(button("Open " + site["name"], lambda url=url: self.open_url(url)))

        def save():
            title = name.get_text().strip()
            value = github.get_text().strip()
            slug = github_repo(value)
            if not title or (value and not slug):
                self.message("Check project details", "Enter a name and a GitHub repository URL if available.", dialog)
                return False
            if key and project.get("clones") and project.get("github") and slug != project["github"]:
                self.message("GitHub link comes from the clone", "Add a separate project to track another GitHub repository.", dialog)
                return False
            if key and not slug and key == project.get("github"):
                self.message("Keep a repository URL", "This project is identified by its GitHub repository.", dialog)
                return False
            projects = dict(self.data["projects"])
            new_key = slug or key or f"project:{title.casefold()}"
            if new_key != key and new_key in projects:
                self.message("Project already exists", "Open it from the Projects page to edit it.", dialog)
                return False
            projects.pop(key, None)
            paths = set(project.get("local_paths", []))
            paths.update(clone["path"] for clone in project.get("clones", []) if not clone["github"])
            projects[new_key] = {"name": title, "github": slug, "status": chosen(status),
                                 "progress": progress.get_text(), "next": next_step.get_text(),
                                 "local_paths": sorted(paths)}
            sites = {url: (site | {"project": new_key} if key and site["project"] == key else site)
                     for url, site in self.data["sites"].items()}
            if self.save(projects=projects, sites=sites):
                self.render()
                return True
            return False

        self.show_form(dialog, save)

    def setup(self):
        actions = box(spacing=8)
        actions.append(button("Import", self.import_snapshot))
        export = button("Export migration", self.export_setup, "primary", "document-save-symbolic")
        actions.append(export)
        self.heading("Linux setup", "Check items to add to your manual reinstall list.", actions)
        items = [item | {"category": setup_category(item)} for item in self.setup_items()]
        order = {category: index for index, category in enumerate(CATEGORIES)}
        items.sort(key=lambda item: (order[item["category"]], not bool(item["path"]), not item["manual"], item["name"].casefold()))
        values = self.filters["Setup"]

        def update_export():
            count = sum(bool(note.get("carry")) for note in self.data["setup_notes"].values())
            export.get_child().get_last_child().set_text(f"Export migration ({count})" if count else "Export migration")

        def filtered():
            query, category, source, marked = values
            notes = self.data["setup_notes"]
            query = query.casefold()
            return [
                item for item in items
                if query in " ".join((item["name"], item["path"], item["category"])).casefold()
                and (category == "All categories" or item["category"] == category)
                and (source == "All sources" or item["kind"] == source)
                and (not marked or notes.get(item["id"], {}).get("carry"))
            ]

        def render_row(target, item):
            note = self.data["setup_notes"].get(item["id"], {})
            source = f"From {note['source_os']}" if note.get("source_os") else ""
            details = " · ".join(filter(None, (self.short_path(item["path"]) or note.get("note"), source)))
            tags = [(item["kind"], False)]
            if item["manual"]:
                tags.append(("Manual install", False))
            check = Gtk.CheckButton(active=bool(note.get("carry")))
            description = f"Add {item['name']} to the migration checklist"
            check.set_tooltip_text(description)
            check.update_property([Gtk.AccessibleProperty.LABEL], [description])

            def toggle(widget):
                selected = widget.get_active()
                if not self.mark_setup_for_migration(item, selected):
                    widget.handler_block(handler)
                    widget.set_active(not selected)
                    widget.handler_unblock(handler)
                elif values[-1]:
                    update_export()
                    refresh()
                else:
                    update_export()

            handler = check.connect("toggled", toggle)
            self.row(target, item["name"], details, tags=tags,
                     action=button("Details", lambda: self.edit_setup(item)), select=check)

        sources = ["All sources", *sorted({item["kind"] for item in items})]
        if values[2] not in sources:
            values[2] = "All sources"
        self.filter_bar("Setup", [["All categories", *CATEGORIES], sources], lambda: refresh(), "Selected only")
        refresh = self.result_list(filtered, render_row, "No setup items match these filters.",
                                   group_by=lambda item: item["category"])
        update_export()
        refresh()

    def mark_setup_for_migration(self, item, selected):
        notes = dict(self.data["setup_notes"])
        current = notes.get(item["id"], {})
        if selected or any(key in current for key in ("note", "install", "source_os", "files")):
            notes[item["id"]] = current | {"name": item["name"], "kind": item["kind"], "carry": selected}
        else:
            notes.pop(item["id"], None)
        return self.save(setup_notes=notes)

    def edit_setup(self, item):
        existing = self.data["setup_notes"].get(item["id"], {})
        dialog, form = self.dialog(item["name"])
        form.append(label(f"{setup_category(item)} · {item['kind']}", "muted", "small"))
        if existing.get("source_os"):
            form.append(label(f"Saved from {existing['source_os']}", "muted", wrap=True))
        if item["path"]:
            form.append(label(item["path"], "muted", wrap=True))
        carry = Gtk.CheckButton(label="Include in migration checklist", active=existing.get("carry", False))
        form.append(carry)
        notes = entry(existing.get("note", ""), "Purpose, caveats, or how you customized it")
        form_field(form, "Notes", notes)
        commands = {}
        suggestions = self.install_suggestions(item)
        for distro in ("Ubuntu", "Arch / CachyOS", "Fedora"):
            commands[distro] = entry(existing.get("install", {}).get(distro, suggestions.get(distro, "")),
                                     "Package name or installation steps")
            form_field(form, f"Install on {distro}", commands[distro])
        candidates = config_files(item)
        if candidates:
            base = Path(item["path"])
            filenames = [str(path.relative_to(base)) if path != base else path.name for path in candidates]
            picker = dropdown(filenames)
            form_field(form, "Local configuration files", picker)
            form.append(button("Preview local file", lambda: self.preview_config(dialog, candidates[picker.get_selected()])))

        def save():
            values = dict(self.data["setup_notes"])
            values[item["id"]] = existing | {
                "name": item["name"], "kind": item["kind"], "carry": carry.get_active(), "note": notes.get_text(),
                "install": {distro: field.get_text() for distro, field in commands.items() if field.get_text()},
            }
            if self.save(setup_notes=values):
                self.render()
                return True
            return False

        self.show_form(dialog, save)

    def install_suggestions(self, item):
        managers = {
            "APT": ("Ubuntu", "sudo apt install"),
            "Snap": ("Ubuntu", "sudo snap install"),
            "Flatpak": ("Ubuntu", "flatpak install"),
            "Pacman": ("Arch / CachyOS", "sudo pacman -S"),
            "RPM": ("Fedora", "sudo dnf install"),
        }
        packages = [item] if item["kind"] in managers else [
            row for row in self.inventory.get("setup", [])
            if row["kind"] in managers and row["name"].split(":")[0] == item["name"]
        ]
        commands = {}
        for package in sorted(packages, key=lambda row: list(managers).index(row["kind"])):
            distro, command = managers[package["kind"]]
            commands.setdefault(distro, f"{command} {shlex.quote(package['name'])}")
        return commands

    def preview_config(self, parent, path):
        try:
            content = read_config(path)
        except (OSError, ValueError) as error:
            self.message("Could not preview this file", str(error), parent)
            return
        dialog, form = self.dialog(path.name, parent)
        view = Gtk.TextView(editable=False, monospace=True, cursor_visible=False)
        view.get_buffer().set_text(content)
        scroller = Gtk.ScrolledWindow(min_content_height=270, max_content_height=350, propagate_natural_height=True)
        scroller.set_child(view)
        form.append(scroller)
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda window, _: window.destroy())
        dialog.present()

    @staticmethod
    def migration_record(item, note):
        record = {
            "name": item["name"], "kind": item["kind"], "note": note.get("note", ""),
            "category": setup_category(item), "install": note.get("install", {}),
        }
        if note.get("source_os"):
            record["source_os"] = note["source_os"]
        return record

    def snapshot(self, items):
        return {"format": "alpaca-os-migration", "version": 1, "source_os": self.inventory.get("os", "Linux"), "items": items}

    def export_setup(self):
        notes = self.data["setup_notes"]
        rows = []
        for item in self.setup_items():
            note = notes.get(item["id"], {})
            if note.get("carry"):
                if "install" not in note:
                    note = note | {"install": self.install_suggestions(item)}
                rows.append(self.migration_record(item, note))
        if not rows:
            self.message("Choose what to bring", "Check the items you want to add to the migration checklist.")
            return
        self.confirm_export(self.snapshot(rows), f"Save a manual reinstall checklist for {len(rows)} selected setup items.")

    def confirm_export(self, snapshot, detail):
        dialog, form = self.dialog("Export migration")
        form.append(label(detail, "muted", wrap=True))
        self.show_form(dialog, lambda: self.choose_export(snapshot), "Choose file…")

    def choose_export(self, snapshot):
        chooser = Gtk.FileChooserNative.new("Save migration export", self.window, Gtk.FileChooserAction.SAVE, "Save", "Cancel")
        chooser.set_current_name("alpaca-os-export.json")

        def accepted(path):
            try:
                write_json(path, snapshot)
            except OSError as error:
                self.message("Could not export migration", str(error))
            else:
                self.message("Migration saved", str(path))

        self.file_response(chooser, accepted)
        return True

    def import_snapshot(self):
        chooser = Gtk.FileChooserNative.new("Open migration export", self.window, Gtk.FileChooserAction.OPEN, "Import", "Cancel")

        def accepted(path):
            try:
                with path.open("rb") as file:
                    payload = file.read(8 * 1024 * 1024 + 1)
                if len(payload) > 8 * 1024 * 1024:
                    raise ValueError("Migration files must be 8 MiB or smaller.")
                snapshot = json.loads(payload)
                imported = self.migration_items(snapshot)
            except (OSError, ValueError) as error:
                self.message("Could not import migration", str(error))
                return
            current = dict(self.data["setup_notes"])
            for key, item in imported.items():
                original = current.get(key, {})
                current[key] = item | original | {
                    "carry": True,
                    "install": item["install"] | original.get("install", {}),
                }
            if self.save(setup_notes=current):
                self.filters["Setup"] = ["", "All categories", "All sources", True]
                self.render()
                self.message("Checklist imported", f"{len(imported)} saved items are ready to review in Setup.")

        self.file_response(chooser, accepted)

    @staticmethod
    def migration_items(snapshot):
        if (not isinstance(snapshot, dict) or snapshot.get("format") != "alpaca-os-migration"
                or snapshot.get("version") != 1 or not isinstance(snapshot.get("items"), list)):
            raise ValueError("Choose an Alpaca OS migration export.")
        imported = {}
        source_os = snapshot.get("source_os")
        for item in snapshot["items"]:
            if not isinstance(item, dict) or any(not isinstance(item.get(key), str) for key in ("name", "kind", "note")):
                raise ValueError("The migration export contains an invalid setup item.")
            install = item.get("install", {})
            if not isinstance(install, dict) or any(not isinstance(value, str) for value in install.values()):
                raise ValueError("The migration export contains invalid installation notes.")
            origin = item.get("source_os") or source_os
            category = setup_category({"name": item["name"], "kind": item["kind"], "category": item.get("category")})
            imported[f"{item['kind']}:{item['name']}"] = {
                "name": item["name"], "kind": item["kind"], "note": item["note"], "carry": True,
                "install": install, "category": category, "source_os": origin if isinstance(origin, str) else "",
            }
        return imported

    def file_response(self, chooser, action):
        def respond(widget, response):
            try:
                if response == Gtk.ResponseType.ACCEPT:
                    file = widget.get_file()
                    path = file.get_path() if file else None
                    if path:
                        action(Path(path))
                    else:
                        self.message("Local file required", "Choose a file on this device.")
            finally:
                widget.destroy()
                self.file_dialogs.discard(widget)

        self.file_dialogs.add(chooser)
        chooser.connect("response", respond)
        chooser.show()

    def related_project(self, url, site):
        if site["project"]:
            return site["project"]
        default_names = {"https://alpaca.web.id": ("portfolio", "porto"), "https://ref-manager.alpaca.web.id": ("ref-manager",)}
        return next((key for key in self.project_groups() if key.split("/")[-1] in default_names.get(url, ())), "")

    def sites(self):
        self.heading("Managed sites", "Keep your domains, projects, and hosting links together.",
                     button("Add site", lambda: self.edit_site(), "primary", "list-add-symbolic"))
        panel = self.panel()
        self.content.append(panel)
        projects = self.project_groups()
        for url, site in sorted(self.data["sites"].items(), key=lambda row: row[0]):
            actions = box(spacing=6)
            actions.append(button("Open", lambda url=url: self.open_url(url)))
            actions.append(button("Edit", lambda url=url, site=site: self.edit_site(url, site)))
            project = projects.get(self.related_project(url, site), {}).get("name")
            detail = " · ".join(filter(None, [url, project, site["hosting"]]))
            self.row(panel, site["name"], detail, action=actions)

    def edit_site(self, old_url="", site=None):
        site = site or {}
        dialog, form = self.dialog("Edit site" if old_url else "Add site")
        name = entry(site.get("name", ""), "Display name")
        url = entry(old_url, "https://example.com")
        hosting = entry(site.get("hosting", ""), "Provider or deployment dashboard")
        projects = self.project_groups()
        keys = ["", *sorted(projects, key=lambda key: projects[key]["name"].casefold())]
        linked = self.related_project(old_url, site) if site else ""
        if linked and linked not in projects:
            keys.append(linked)
        selector = dropdown(["Automatic / unlinked", *[projects.get(key, {}).get("name", key) for key in keys[1:]]])
        if linked:
            selector.set_selected(keys.index(linked))
        for title, field in (("Name", name), ("Site URL", url), ("Project", selector), ("Hosting", hosting)):
            form_field(form, title, field)

        def save():
            target = http_url(url.get_text())
            title = name.get_text().strip()
            sites = dict(self.data["sites"])
            if not title or not target:
                self.message("Check site details", "Enter a name and a complete HTTP or HTTPS URL.", dialog)
                return False
            if target != old_url and target in sites:
                self.message("Site already exists", "Edit the existing site from this list.", dialog)
                return False
            sites.pop(old_url, None)
            sites[target] = {"name": title, "project": keys[selector.get_selected()], "hosting": hosting.get_text().strip()}
            if self.save(sites=sites):
                self.render()
                return True
            return False

        self.show_form(dialog, save)

    def settings(self):
        self.heading("Settings", "Scan folders, project matching, and desktop appearance")
        appearance = self.panel()
        appearance.append(label("Appearance", "section-title"))
        theme_ids = list(THEMES)
        themes = dropdown([name for name, _, _ in THEMES.values()])
        themes.set_selected(theme_ids.index(resolve_theme(self.data["theme"])))

        def change_theme(widget, _property):
            current = resolve_theme(self.data["theme"])
            selected = theme_ids[widget.get_selected()]
            if selected != current:
                if self.save(theme=selected):
                    self.apply_theme(selected)
                else:
                    widget.set_selected(theme_ids.index(current))

        themes.connect("notify::selected", change_theme)
        form_field(appearance, "App theme", themes)
        self.content.append(appearance)

        panel = self.panel()
        self.content.append(panel)
        detected_owner = self.inventory.get("detected_github_owner", "")
        owner = entry(self.data["github_owner"], detected_owner or "GitHub username")
        form_field(panel, "GitHub username", owner)
        owner_help = (f"Detected from local Git history: {detected_owner}. Enter a username to override it."
                      if detected_owner else "Enter your GitHub username to recognize repos from matching remotes.")
        panel.append(label(owner_help, "muted", wrap=True))
        roots = entry(", ".join(self.data["roots"]), str(Path.home()))
        form_field(panel, "Repository scan folders", roots)
        panel.append(label("Separate folders with commas. Leave blank to scan your home folder.", "muted", wrap=True))

        def update():
            if self.scanning:
                self.message("Scan in progress", "Wait for the current scan before changing scan folders.")
                return
            username = owner.get_text().strip()
            if username and (not username.replace("-", "").isalnum() or not username.isascii()):
                self.message("Check GitHub username", "Enter the account name without a URL.")
                return
            raw = roots.get_text().split(",")
            paths = list(dict.fromkeys(str(Path(value.strip()).expanduser().resolve()) for value in raw if value.strip()))
            if self.save(github_owner=username, roots=paths):
                self.start_scan()
                self.render()

        panel.append(button("Save settings", update, "primary"))
        local = self.panel()
        local.append(label("Local data", "section-title"))
        local.append(label(str(self.store.path), "muted", wrap=True))
        local.append(label("Inventory and notes are stored here. Exports are saved where you choose.", "muted", wrap=True))
        self.content.append(local)
        try:
            blur = blur_settings()
        except GLib.Error:
            blur = None
        if blur is not None:
            desktop = self.panel()
            desktop.append(label("Desktop appearance", "section-title"))
            theme = Gtk.Settings.get_default().get_property("gtk-theme-name")
            desktop.append(label(f"GTK theme · {theme}", "muted", wrap=True))

            def update_blur():
                try:
                    result = exclude_from_blur(blur)
                except (GLib.Error, RuntimeError) as error:
                    self.message("Could not update Blur My Shell", str(error))
                else:
                    self.message("Blur My Shell", result)

            exclude = button("Exclude from Blur My Shell", update_blur, icon="preferences-system-symbolic")
            exclude.set_halign(Gtk.Align.START)
            desktop.append(exclude)
            self.content.append(desktop)
        if errors := self.inventory.get("errors"):
            report = self.panel()
            report.append(label("Skipped folders", "section-title"))
            report.append(label("These folders could not be read during the scan. Other folders were still scanned.",
                                "muted", wrap=True))
            for error in errors[:25]:
                detail = label(error, "small", "muted", wrap=True)
                detail.set_selectable(True)
                report.append(detail)
            if len(errors) > 25:
                report.append(label(f"{len(errors) - 25} additional unreadable folders", "small", "muted"))
            self.content.append(report)

    def open_url(self, url):
        if safe := http_url(url):
            try:
                Gio.AppInfo.launch_default_for_uri(safe, None)
            except GLib.Error as error:
                self.message("Could not open the browser", error.message)

    def dialog(self, title, parent=None):
        dialog = Gtk.Dialog(title=title, transient_for=parent or self.window, modal=True)
        self.style_window(dialog)
        dialog.set_default_size(515, -1)
        form = box(True, 8)
        form.set_margin_start(18)
        form.set_margin_end(18)
        form.set_margin_top(16)
        form.set_margin_bottom(16)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, max_content_height=520,
                                      propagate_natural_height=True)
        scroller.set_child(form)
        dialog.get_content_area().append(scroller)
        return dialog, form

    def show_form(self, dialog, action, submit="Save"):
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(submit, Gtk.ResponseType.ACCEPT).add_css_class("primary")
        dialog.set_default_response(Gtk.ResponseType.ACCEPT)

        def respond(window, response):
            if response != Gtk.ResponseType.ACCEPT or action():
                window.destroy()

        dialog.connect("response", respond)
        dialog.present()

    def message(self, title, detail, parent=None):
        dialog, form = self.dialog(title, parent)
        form.append(label(detail, "muted", wrap=True))
        dialog.add_button("Close", Gtk.ResponseType.CLOSE)
        dialog.connect("response", lambda window, _: window.destroy())
        dialog.present()
