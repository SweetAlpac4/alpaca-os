# Alpaca OS

A local Linux desktop workspace for keeping track of projects, Git repositories, system setup, and personal sites.

Alpaca OS brings the things scattered across your machine into one place. Find an old clone, check its latest commits, mark a project as paused, or build a checklist of tools to reinstall when you move to another distro.

Built with Python, GTK 4, and Libadwaita.

## Features

| View | What you can do |
| --- | --- |
| **Overview** | See repository, project, setup, and site counts, review pending repos, and explore a calendar-year Git activity heatmap. |
| **Projects** | Detect personal projects from local Git identity and GitHub remotes, group multiple clones, record progress and next steps, and browse recent commits. |
| **Repositories** | Search local clones, inspect branches and working-tree changes, apply tags in bulk, and move unused folders to Trash. |
| **Setup** | Browse installed packages and configuration by category, add notes, and select items for a manual reinstall checklist. |
| **Sites** | Keep site URLs, linked projects, and hosting notes together. |
| **Settings** | Choose repository scan folders, override the detected GitHub account, and manage the Blur My Shell exception. |

## Installation

Install the desktop dependencies for your distro.

### Ubuntu / Debian

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 git
```

### Arch / CachyOS

```bash
sudo pacman -S python-gobject gtk4 libadwaita git
```

### Fedora

```bash
sudo dnf install python3-gobject gtk4 libadwaita git
```

Clone the repository and run the installer once for your desktop user.

```bash
git clone https://github.com/SweetAlpac4/alpaca-os.git
cd alpaca-os
./install
```

## Open Alpaca OS

Search for **Alpaca OS** in your application menu and click its icon. On GNOME, press **Super**, type **Alpaca OS**, and open it. You can pin it to your dock for quicker access.

To launch it from any terminal, use the short command.

```bash
alpaca-os
```

The installer registers an application-menu entry and icon, and adds the command to `~/.local/bin`. If your shell reports `command not found`, add the following line to your shell configuration, such as `~/.zshrc` or `~/.bashrc`, then open a new terminal.

```bash
export PATH="$HOME/.local/bin:$PATH"
```

The launcher points to this checkout. Run `./install` again after moving the folder or to update its launcher icon. You can also run `./launch.py` directly from the checkout.

## First launch

Alpaca OS automatically scans your home folder and displays the latest saved inventory while the scan runs. Use **Scan device** to refresh the results, or change the repository scan folders in **Settings**.

Repository discovery skips symlinked directories and common dependency, cache, and application-data trees. Add a specific folder in Settings to scan another location. Folders that cannot be read appear under **Skipped folders**.

### Track your projects

Projects are recognized using local Git identity, commit history, and matching GitHub remotes. Set a GitHub username in Settings to override the detected account, or classify a repo manually from **Repositories → Details**.

Each project can have a status, a progress note, and a next step. The project list shows the latest local commit. **Git log** displays up to 50 commits from a selected clone, with an option to include all local branches.

The activity heatmap covers the current calendar year. It counts commits across local branches and counts the same commit once across multiple clones. Hover a day to see its date and commit count. The graph reflects the local scan and includes commits by all authors.

### Clean up local clones

Select one or more repositories and choose **Move selected to Trash**. The confirmation shows the folder paths and checks for uncommitted changes, local stashes, and commits absent from cached GitHub references.

Those references reflect previously fetched Git history. Review any work you still need on GitHub before confirming.

The selected local folders move to the desktop Trash, including ignored files and nested folders. GitHub repositories stay available. Restore a folder through Trash if needed, or empty Trash to reclaim storage.

### Understand your Linux setup

Setup discovers packages from the package managers available on the machine, including APT, Snap, Flatpak, Pacman, and RPM. It also lists XDG configuration entries, common dotfiles, user scripts, and user services.

Items are grouped automatically using package metadata and known names. Categories include Shell & Terminal, Development, Desktop & Appearance, Apps & Media, Network & Security, System & Services, and Libraries & Runtimes. Unrecognized items appear under Other.

Filter by category or source, search for a tool, and open **Details** to add notes or installation steps for Ubuntu, Arch / CachyOS, and Fedora. Suggested commands use known package names from the scanned machine. Fill in the relevant steps for your target distro.

## Moving to another distro

1. In **Setup**, check the tools and configuration entries you want to remember.
2. Use **Selected only** to review the selection, then choose **Export migration**.
3. Save the JSON checklist somewhere you can access after switching systems.
4. On the new distro, install Alpaca OS and choose **Setup → Import**.
5. Review the saved notes and install the tools manually.

The export contains item names, categories, package sources, distro information, notes, and installation steps. Configuration contents, cloned repositories, and local paths stay on the original machine. Local file previews help you inspect configuration while using that machine.

## Desktop controls

- **Ctrl+1–6** switches between the six main views.
- **Ctrl+F** focuses search on searchable views.
- Clicking a repository name toggles its selection.
- Dragging the Overview divider adjusts the dashboard columns.
- The header's list button switches to extra compact rows and remembers the preference.
- **Settings → Appearance → App theme** switches palettes immediately and remembers the selection. Choose Alpaca Dark, GitHub Light or Dark, Catppuccin Mocha, Tokyo Night, macOS Light or Dark, Dracula, or Nord.

The default Alpaca Dark palette uses dark surfaces and restrained blue accents. Alpaca OS includes Phosphor icons and uses Adwaita Sans for interface text and MesloLGS NF for headings and Git metadata, with fallback fonts when those families are unavailable.

When MacTahoe is active and its matching solid variant is installed, the app uses that variant as its underlying GTK theme.

For GNOME with Blur My Shell, open **Settings → Desktop appearance → Exclude from Blur My Shell**, or run the following command in your desktop session.

```bash
alpaca-os --exclude-blur
```

## Local data

Inventory, tags, project notes, sites, and preferences are saved in the XDG data directory.

```text
${XDG_DATA_HOME:-~/.local/share}/alpaca-os/state.json
```

Keep this data directory separate from the source checkout. The app can scan and export offline. Opening a GitHub or site link launches your browser. No GitHub token or application `.env` is required.

The repository's `.gitignore` excludes local environment files, private-key file patterns, Python caches, and generated migration exports. Review exported notes before sharing them.

## Icon credits

The interface icons and terminal launcher mark are adapted from Phosphor Icons 2.1.10. Their MIT license is included in [alpaca_os/icons/LICENSE](alpaca_os/icons/LICENSE).
