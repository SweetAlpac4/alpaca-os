"""Group setup records by purpose using local package metadata and known names."""

SHELL = "Shell & terminal"
DEV = "Development"
DESKTOP = "Desktop & appearance"
APPS = "Apps & media"
NETWORK = "Network & security"
SYSTEM = "System & services"
LIBS = "Libraries & runtimes"
OTHER = "Other"
CATEGORIES = (SHELL, DEV, DESKTOP, APPS, NETWORK, SYSTEM, LIBS, OTHER)

PACKAGE_SECTIONS = {
    SHELL: {"shells"},
    DEV: {"database", "debug", "devel", "interpreters", "javascript", "vcs"},
    DESKTOP: {"fonts", "gnome", "kde", "localization", "translations", "x11", "xfce"},
    APPS: {"editors", "games", "graphics", "hamradio", "mail", "office", "science", "sound", "video", "web"},
    NETWORK: {"comm", "httpd", "net"},
    SYSTEM: {"admin", "base", "kernel", "metapackages", "otherosfs"},
    LIBS: {"introspection", "java", "libdevel", "libs", "oldlibs", "perl", "python"},
}
SECTION_CATEGORY = {section: category for category, sections in PACKAGE_SECTIONS.items() for section in sections}

NAME_FAMILIES = {
    SHELL: (
        "alacritty", "atuin", "bash", "bat", "btop", "dash", "eza", "fastfetch", "fish", "foot", "fzf",
        "ghostty", "htop", "inputrc", "kitty", "konsole", "neofetch", "oh-my-zsh", "powershell",
        "ripgrep", "starship", "terminator", "tmux", "wezterm", "zsh", "zoxide",
    ),
    DEV: (
        "antigravity", "arduino", "clang", "cmake", "code", "codex", "containerd", "docker", "emacs", "gcc",
        "gdb", "gh", "git", "go", "golang", "jetbrains", "k9s", "kubectl", "make", "mcphub",
        "mongodb", "neovim", "nvim", "nodejs", "npm", "nvm", "pipx", "podman", "postgresql",
        "rust", "rustup", "uv", "vim", "vscode", "vscodium", "zed",
    ),
    DESKTOP: (
        "autostart", "cinnamon", "dconf", "fontconfig", "fonts", "gnome", "gtk", "hyprland", "kde",
        "kvantum", "mactahoe", "mutter", "nautilus", "plasma", "sway", "waybar", "xfce",
        "xdg", "xorg", "yaru",
    ),
    APPS: (
        "audacity", "blender", "brave", "chromium", "discord", "evince", "ffmpeg", "firefox", "flameshot",
        "freedownloadmanager", "gimp", "gthumb", "heroic", "inkscape", "kdenlive", "libreoffice", "mpv",
        "obs-studio", "obsidian", "signal", "slack", "spotify", "steam", "telegram", "thunderbird", "vlc",
    ),
    NETWORK: (
        "aircrack", "apache2", "ca-certificates", "cloudflare-warp", "curl", "dnsmasq", "freeradius",
        "gnupg", "gpg", "hostapd", "iproute2", "networkmanager", "network-manager", "nmap", "nginx",
        "openssh", "openvpn", "tailscale", "ufw", "wget", "wireguard",
    ),
    SYSTEM: (
        "alsa", "apt", "cloud-init", "coreutils", "dbus", "efibootmgr", "flatpak", "fwupd", "grub",
        "linux", "mesa", "modprobe", "mount", "nvidia", "pipewire", "polkit", "pulseaudio", "snapd",
        "systemd", "udev", "upower", "wireplumber",
    ),
}
CATEGORY_BY_NAME = {name: category for category, names in NAME_FAMILIES.items() for name in names}
DOTFILES = {
    ".bash_aliases": SHELL, ".bash_profile": SHELL, ".bashrc": SHELL, ".profile": SHELL, ".aliases": SHELL,
    ".zprofile": SHELL, ".zshrc": SHELL, ".gitconfig": DEV, ".vimrc": DEV, ".nanorc": DEV, ".xprofile": DESKTOP,
}
PACKAGE_KINDS = {"APT", "RPM", "Pacman", "Snap", "Flatpak"}


def setup_category(item):
    if item.get("category") in CATEGORIES:
        return item["category"]
    name = item["name"].lower().split(":", 1)[0]
    kind = item["kind"]
    if kind == "User service":
        return SYSTEM
    if kind == "Flatpak":
        name = name.rsplit(".", 1)[-1]
    if name in DOTFILES:
        return DOTFILES[name]

    section = item.get("section", "").rsplit("/", 1)[-1]
    library_section = section in {"libs", "oldlibs", "libdevel", "introspection"}
    library_name = name.startswith(("python3-", "gir1.", "gstreamer1.0-", "node-", "qml-module-", "ruby-", "lib"))
    snap_runtime = kind == "Snap" and (
        name in {"bare", "core"} or (name.startswith("core") and name[4:].isdigit())
        or name.startswith(("gnome-3", "gnome-4", "mesa-"))
    )
    if snap_runtime or (kind in PACKAGE_KINDS and (library_section or (library_name and not name.startswith("libreoffice")))):
        return LIBS

    part = name.lstrip(".").removesuffix(".conf")
    while part:
        if category := CATEGORY_BY_NAME.get(part):
            return category
        part, separator, _ = part.rpartition("-")
        if not separator:
            break

    if section_category := SECTION_CATEGORY.get(section):
        return section_category
    if kind == "Script":
        return SHELL
    if kind in {"Snap", "Flatpak"}:
        return APPS
    return OTHER
