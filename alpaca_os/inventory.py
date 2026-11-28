import os
import re
import shutil
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


SKIP_DIRECTORIES = {
    ".cache", ".cargo", ".git", ".gnupg", ".gradle", ".mozilla", ".npm", ".ssh",
    ".steam", ".venv", ".wine", "__pycache__", "node_modules", "site-packages",
}
SKIP_HOME_TREES = {
    ".config", ".local/share", ".local/state", ".npm", ".nvm", ".sdkman", ".var/app", "snap",
}
GITHUB_NAME = re.compile(r"[a-zA-Z0-9_.-]+")
GITHUB_ACCOUNT = re.compile(r"[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*")
GIT_ENV = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
GIT_ENV["GIT_OPTIONAL_LOCKS"] = "0"
GIT_ENV["GIT_NO_LAZY_FETCH"] = "1"
LOG_ARGS = ("log", "--no-show-signature", "--no-notes")


def run(args, *, cwd=None, env=None, timeout=8):
    try:
        result = subprocess.run(
            args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace", timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def github_repo(value):
    value = value.strip()
    if re.match(r"^(?:[^/@:]+@)?github\.com:", value, re.I):
        value = "ssh://github.com/" + value.split(":", 1)[1]
    try:
        remote = urlsplit(value)
        if remote.scheme not in {"https", "http", "ssh", "git"} or remote.hostname != "github.com":
            return ""
        owner, name = remote.path.strip("/").removesuffix(".git").split("/")
    except ValueError:
        return ""
    if all(GITHUB_NAME.fullmatch(part) and part not in {".", ".."} for part in (owner, name)):
        return f"{owner}/{name}".lower()
    return ""


def git_at(path, *args):
    return run(["git", "--no-pager", "-C", str(path), *args], env=GIT_ENV)


def commit_history(path, *, all_branches=False, limit=50):
    if not path.is_dir():
        return None
    refs = ("--branches", "HEAD") if all_branches else ("HEAD",)
    result = git_at(path, *LOG_ARGS, "-z", f"-{limit}", "--format=tformat:%H%x00%cI%x00%an%x00%s", *refs, "--")
    if result is None:
        return None
    if not result:
        return []
    fields = result.removesuffix("\0").split("\0")
    return [{"hash": sha, "date": date, "author": author, "subject": subject}
            for sha, date, author, subject in zip(fields[0::4], fields[1::4], fields[2::4], fields[3::4], strict=True)]


def activity_history(repos, today):
    start = today.replace(month=1, day=1)

    def read(repo):
        refs = ["--branches"]
        if repo["commit"]:
            refs.append("HEAD")
        return git_at(Path(repo["path"]), *LOG_ARGS, f"--since={start.isoformat()} 00:00:00",
                      "--format=%H %cI", *refs, "--")

    commits = {}
    unavailable = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for result in pool.map(read, repos):
            if result is None:
                unavailable += 1
                continue
            for line in result.splitlines():
                sha, _, timestamp = line.partition(" ")
                day = datetime.fromisoformat(timestamp).astimezone().date()
                if start <= day <= today:
                    commits[sha] = day.isoformat()
    days = defaultdict(int)
    for day in commits.values():
        days[day] += 1
    return {"days": dict(days), "unavailable": unavailable, "through": today.isoformat(), "year": today.year}


def repo_details(discovered):
    path, bare = discovered

    def git(*args):
        return git_at(path, *args)

    if not bare:
        root = git("rev-parse", "--show-toplevel")
        if root is None or Path(root.rstrip("\n")).resolve() != path.resolve():
            return None

    remote_names = []
    github = ""
    github_remote = ""
    upstream = ""
    remotes = git("config", "--local", "--no-includes", "--null", "--get-regexp", r"^remote\..*\.url$")
    for record in (remotes or "").split("\0"):
        key, separator, url = record.partition("\n")
        if separator:
            name = key.removeprefix("remote.").removesuffix(".url")
            remote_names.append(name)
            if candidate := github_repo(url):
                if name == "upstream":
                    upstream = candidate
                if not github or name == "origin":
                    github = candidate
                    github_remote = name

    # Status can invoke configured filters. Disable those and filesystem monitors.
    filters = git("config", "--name-only", "--null", "--get-regexp", r"^filter\..*\.(process|clean|required)$")
    overrides = ["-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false"]
    for key in (filters or "").split("\0"):
        if key:
            value = "false" if key.lower().endswith(".required") else ""
            overrides.extend(["-c", f"{key}={value}"])
    status = None if bare else git(
        *overrides, "status", "--porcelain=v1", "-z", "--untracked-files=normal", "--ignore-submodules=all"
    )
    branch = git("symbolic-ref", "--quiet", "--short", "HEAD")
    latest = commit_history(path, limit=1)
    head = latest[0] if latest else {}
    return {
        "path": str(path),
        "name": path.name,
        "github": github,
        "github_remote": github_remote,
        "fork_hint": bool(github_remote == "origin" and upstream and upstream != github),
        "remotes": sorted(set(remote_names)),
        "branch": (branch or "").strip(),
        "commit": head.get("date", ""),
        "commit_subject": head.get("subject", ""),
        "dirty": None if status is None else bool(status),
        "bare": bare,
    }


def detect_project_owner(repos, emails=None, configured=None):
    if emails is None:
        raw = run(["git", "config", "--global", "--get-all", "user.email"], env=GIT_ENV)
        emails = set((raw or "").casefold().splitlines())
    if configured is None:
        configured = (run(["git", "config", "--global", "--get", "github.user"], env=GIT_ENV) or "").strip()
    usernames = {address.partition("@")[0].split("+", 1)[-1] for address in emails
                 if address.endswith("@users.noreply.github.com")}
    owner = configured.casefold() if GITHUB_ACCOUNT.fullmatch(configured) else ""
    if not owner and len(usernames) == 1:
        candidate = next(iter(usernames))
        if GITHUB_ACCOUNT.fullmatch(candidate):
            owner = candidate

    def evidence(repo):
        path = Path(repo["path"])
        if not emails or not repo["commit"] or repo.get("fork_hint"):
            return False, False
        if repo["remotes"]:
            if owner or not repo["github"]:
                return False, False
            commit_authors = git_at(path, *LOG_ARGS, "-20", "--format=%ae", "HEAD", "--") or ""
            if emails.isdisjoint(commit_authors.casefold().splitlines()):
                return False, False
        if (git_at(path, "rev-parse", "--is-shallow-repository") or "").strip() != "false":
            return False, bool(repo["github"])
        root_authors = git_at(path, *LOG_ARGS, "--max-parents=0", "--format=%ae", "HEAD", "--") or ""
        authors = set(root_authors.casefold().splitlines())
        return bool(authors) and authors <= emails, bool(repo["github"])

    activity = defaultdict(set)
    founders = set()
    with ThreadPoolExecutor(max_workers=6) as pool:
        for repo, (owns_first_commit, recent_match) in zip(repos, pool.map(evidence, repos), strict=True):
            if not repo["remotes"] and owns_first_commit:
                repo["local_project_hint"] = True
            if recent_match:
                account = repo["github"].split("/", 1)[0]
                activity[account].add(repo["github"])
                if owns_first_commit:
                    founders.add(account)
    if owner or not activity:
        return owner
    ranked = sorted(activity, key=lambda account: len(activity[account]), reverse=True)
    first = ranked[0]
    if first in founders and len(activity[first]) >= 2 and (len(ranked) == 1 or len(activity[first]) > len(activity[ranked[1]])):
        return first
    return ""


def folder_identity(path):
    resolved = path.resolve(strict=True)
    if path != resolved or not resolved.is_dir():
        raise ValueError("This repository path changed or points through a symbolic link. Scan again before moving it.")
    stat = resolved.stat()
    return stat.st_dev, stat.st_ino


def top_level_repositories(repos):
    ordered = sorted(repos, key=lambda repo: (len(Path(repo["path"]).parts), repo["path"]))
    roots = {}
    for repo in ordered:
        path = Path(repo["path"])
        if not any(path.is_relative_to(root) for root in roots):
            roots[path] = repo
    return list(roots.values())


def inspect_repo_for_trash(repo):
    path = Path(repo["path"])
    identity = folder_identity(path)
    if Path.home().resolve().is_relative_to(path) or Path(__file__).resolve().is_relative_to(path):
        raise ValueError("This folder contains your home directory or the running Alpaca OS checkout.")
    if repo["bare"]:
        bare = git_at(path, "rev-parse", "--is-bare-repository", "--absolute-git-dir")
        if bare is None or bare.splitlines() != ["true", str(path)]:
            raise ValueError("This folder is no longer a bare Git repository. Scan again to refresh the inventory.")
    else:
        marker = path / ".git"
        if not marker.is_dir() or marker.is_symlink():
            raise ValueError("This checkout uses a separate Git directory or belongs to another repository. Manage it from its parent checkout.")

    worktrees = git_at(path, "worktree", "list", "--porcelain", "-z")
    if worktrees is None or sum(field.startswith("worktree ") for field in worktrees.split("\0")) != 1:
        raise ValueError("This repository has linked worktrees or Git could not verify them. Review its worktrees before moving the folder.")

    details = repo_details((path, repo["bare"]))
    if details is None:
        raise ValueError("This path is no longer a Git repository. Scan again to refresh the inventory.")
    if folder_identity(path) != identity:
        raise ValueError("The folder changed during the check. Scan again before moving it.")

    warnings = []
    if details["dirty"]:
        warnings.append("There are uncommitted changes or untracked files.")
    if details["dirty"] is None and not repo["bare"]:
        warnings.append("Git could not read the working-tree status.")
    if git_at(path, "rev-parse", "--verify", "--quiet", "refs/stash"):
        warnings.append("This repository has a local stash.")

    remote = details["github_remote"]
    remote_refs = git_at(path, "for-each-ref", "--count=1", "--format=%(refname)", f"refs/remotes/{remote}/") if remote else None
    if not details["github"]:
        warnings.append("No GitHub remote was found for this repository.")
    elif not remote_refs or not details["commit"]:
        warnings.append("There is no recorded GitHub history to compare with this checkout.")
    else:
        count = git_at(path, "rev-list", "--count", "HEAD", "--branches", "--tags", "--not", f"--remotes={remote}")
        if count is None:
            warnings.append("Git could not compare local commits with the cached GitHub references.")
        elif int(count) > 0:
            warnings.append(f"{int(count)} local commit(s) are absent from the cached GitHub references.")
    return path, identity, details["github"], warnings


def discover_repos(roots, notify):
    candidates = set()
    errors = []
    ignored = {Path.home() / path for path in SKIP_HOME_TREES}
    for root in roots:
        if not root.is_dir():
            errors.append(f"Folder unavailable: {root}")
            continue
        for directory, dirs, files in os.walk(root, followlinks=False, onerror=lambda error: errors.append(str(error))):
            path = Path(directory)
            dirs[:] = [name for name in dirs if name not in SKIP_DIRECTORIES and (path / name) not in ignored]
            if (path / ".git").is_dir() or ".git" in files:
                candidates.add((path, False))
            elif "HEAD" in files and "config" in files and {"objects", "refs"}.issubset(dirs):
                candidates.add((path, True))
                dirs.clear()
    repos = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        ordered = sorted(candidates)
        for index, repo in enumerate(pool.map(repo_details, ordered), 1):
            if repo is not None:
                repos.append(repo)
            if index % 10 == 0 or index == len(ordered):
                notify(f"Reading Git metadata · {index}/{len(ordered)}")
    return repos, errors


def config_root():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def setup_inventory():
    rows = {}

    def add(kind, name, path="", manual=False, section=""):
        key = f"{kind}:{name}"
        rows[key] = {"id": key, "kind": kind, "name": name, "path": str(path), "manual": manual}
        if section:
            rows[key]["section"] = section

    def files_at(folder, kind, prefix=""):
        if folder.is_dir():
            try:
                for path in sorted(folder.iterdir()):
                    if path.is_file() or path.is_dir() or path.is_symlink():
                        add(kind, f"{prefix}{path.name}", path)
            except OSError:
                pass

    manual = set((run(["apt-mark", "showmanual"], timeout=20) or "").splitlines())
    commands = {
        "APT": ["dpkg-query", "-W", "-f=${db:Status-Status}\t${binary:Package}\t${Section}\n"],
        "Snap": ["snap", "list"],
        "Flatpak": ["flatpak", "list", "--app", "--columns=application"],
        "Pacman": ["pacman", "-Qq"],
        "RPM": ["rpm", "-qa", "--qf", "%{NAME}\n"],
    }
    for kind, args in commands.items():
        if not shutil.which(args[0]):
            continue
        result = (run(args, timeout=20) or "").splitlines()
        if kind == "APT":
            for line in result:
                fields = line.split("\t")
                if len(fields) == 3 and fields[0] == "installed":
                    _, name, section = fields
                    add(kind, name, manual=name in manual or name.split(":")[0] in manual, section=section)
            continue
        elif kind == "Snap":
            names = [line.split()[0] for line in result[1:] if line.strip()]
        else:
            names = [line.strip() for line in result if line.strip()]
        for name in names:
            add(kind, name)

    home = Path.home()
    config = config_root()
    files_at(config, "Config")
    files_at(home / ".local/bin", "Script")
    files_at(home / ".config/systemd/user", "User service")
    if config != home / ".config":
        files_at(config / "systemd/user", "User service")
    for name in (
        ".bashrc", ".bash_profile", ".bash_aliases", ".profile", ".zshrc", ".zprofile",
        ".gitconfig", ".vimrc", ".tmux.conf", ".inputrc", ".aliases", ".nanorc", ".xprofile",
    ):
        if (home / name).is_file():
            add("Dotfile", name, home / name)
    return sorted(rows.values(), key=lambda item: (not bool(item["path"]), not item["manual"], item["name"].casefold()))


def scan(roots, notify):
    notify("Reading installed packages and user configuration…")
    setup = setup_inventory()
    notify("Finding Git repositories…")
    repos, errors = discover_repos(roots, notify)
    notify("Matching local projects to Git history…")
    owner = detect_project_owner(repos)
    notify("Reading recent Git activity…")
    activity = activity_history(repos, datetime.now().astimezone().date())
    try:
        os_name = next(
            line.split("=", 1)[1].strip('"')
            for line in Path("/etc/os-release").read_text().splitlines()
            if line.startswith("PRETTY_NAME=")
        )
    except (OSError, StopIteration):
        os_name = "Linux"
    return {
        "repos": repos,
        "detected_github_owner": owner,
        "git_activity": activity,
        "setup": setup,
        "os": os_name,
        "scanned_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "errors": errors,
        "roots": [str(root) for root in roots],
    }


def config_files(item):
    if item["kind"] not in {"Config", "Dotfile", "Script", "User service"} or not item["path"]:
        return []
    root = Path(item["path"])
    candidates = [root]
    if root.is_dir() and not root.is_symlink():
        candidates = []
        for current, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRECTORIES and not name.startswith("."))
            candidates.extend(Path(current) / name for name in sorted(files))
            if len(candidates) >= 200:
                break
    return [path for path in candidates[:200] if previewable(path) and path.is_file() and not path.is_symlink()]


def previewable(path):
    name = path.name.lower()
    return (
        name not in {".env", ".envrc", ".git-credentials", "credentials", "credentials.json"}
        and not name.startswith((".env.", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"))
        and path.suffix.lower() not in {".key", ".pem", ".p12", ".pfx"}
    )


def read_config(path):
    if not previewable(path) or path.is_symlink() or not path.is_file():
        raise ValueError("Choose a regular configuration file.")
    with path.open("rb") as file:
        content = file.read(64 * 1024 + 1)
    if len(content) > 64 * 1024 or b"\0" in content:
        raise ValueError("Preview supports text files up to 64 KiB.")
    return content.decode("utf-8")
