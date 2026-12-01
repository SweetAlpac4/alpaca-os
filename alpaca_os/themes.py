from pathlib import Path


DEFAULT_THEME = "alpaca"

# Each palette provides the same GTK color roles in this order.
COLOR_ROLES = (
    "bg", "surface", "raised", "border", "text", "muted", "accent",
    "accent_text", "success", "warning", "danger",
)
THEMES = {
    "alpaca": ("Alpaca Dark", True, (
        "#111318", "#171a20", "#21252d", "#2d323c", "#cbd0d8", "#949ca9",
        "#81a8d0", "#111318", "#9fbfac", "#cbbb9e", "#e4a1aa",
    )),
    "github-light": ("GitHub Light", False, (
        "#ffffff", "#f6f8fa", "#eaeef2", "#d0d7de", "#1f2328", "#57606a",
        "#0969da", "#ffffff", "#1a7f37", "#7d4e00", "#cf222e",
    )),
    "github-dark": ("GitHub Dark", True, (
        "#0d1117", "#161b22", "#21262d", "#30363d", "#e6edf3", "#8b949e",
        "#58a6ff", "#0d1117", "#3fb950", "#d29922", "#f85149",
    )),
    "catppuccin-mocha": ("Catppuccin Mocha", True, (
        "#1e1e2e", "#181825", "#313244", "#45475a", "#cdd6f4", "#a6adc8",
        "#cba6f7", "#1e1e2e", "#a6e3a1", "#f9e2af", "#f38ba8",
    )),
    "tokyo-night": ("Tokyo Night", True, (
        "#1a1b26", "#16161e", "#24283b", "#414868", "#c0caf5", "#a0a9cf",
        "#7aa2f7", "#1a1b26", "#9ece6a", "#e0af68", "#f7768e",
    )),
    "mac-light": ("macOS Light", False, (
        "#f5f5f7", "#ffffff", "#ececf0", "#d1d1d6", "#1d1d1f", "#626267",
        "#005fc9", "#ffffff", "#1b7530", "#805100", "#c52632",
    )),
    "mac-dark": ("macOS Dark", True, (
        "#1e1e20", "#28282a", "#343437", "#48484a", "#f5f5f7", "#aeaeb2",
        "#66b4ff", "#1e1e20", "#66d980", "#ffd166", "#ff8089",
    )),
    "dracula": ("Dracula", True, (
        "#282a36", "#21222c", "#343746", "#44475a", "#f8f8f2", "#b1b5ca",
        "#ff79c6", "#282a36", "#50fa7b", "#f1fa8c", "#ff7777",
    )),
    "nord": ("Nord", True, (
        "#2e3440", "#292e39", "#3b4252", "#4c566a", "#eceff4", "#b6bfce",
        "#88c0d0", "#2e3440", "#a3be8c", "#ebcb8b", "#ef9ba4",
    )),
}


def resolve_theme(value):
    return value if isinstance(value, str) and value in THEMES else DEFAULT_THEME


def theme_css(theme):
    _, _, colors = THEMES[theme]
    palette = "".join(f"@define-color ao_{role} {color};\n" for role, color in zip(COLOR_ROLES, colors))
    return (palette + Path(__file__).with_name("style.css").read_text(encoding="utf-8")).encode("utf-8")
