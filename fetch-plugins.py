#!/usr/bin/env python3
"""
fetch-plugins.py — bootstrap a full Neovim config + plugins onto a host
using ONLY plain-text / JSON endpoints. No git clone, no binary downloads.

Two phases:
  1. Pull YOUR config (init.lua, plugin/, lua/, snippets/, lock, ...) from the
     repo below into Neovim's config dir (stdpath('config')).
  2. Pull every plugin in nvim-pack-lock.json into Neovim's data pack dir
     (stdpath('data')/site/pack/manual/start), where Neovim loads it natively.

Reachability required on the target machine:
  * api.github.com            (repo file-tree listing, returned as JSON)
  * raw.githubusercontent.com (raw file contents, plain text)
  * codeberg.org + /api/v1    (only because you use andyg/leap.nvim)

Usage:
  python fetch-plugins.py                  # do both phases
  FETCH_CONFIG=0  python fetch-plugins.py  # plugins only
  FETCH_PLUGINS=0 python fetch-plugins.py  # config only

Optional env vars:
  GITHUB_TOKEN   PAT (public-read) or `gh auth token`; lifts api limit 60->5000/hr
  CONFIG_REPO    your config repo, e.g. LukePeltier/neovim-config
  CONFIG_REF     branch or 40-char commit to pull (default: offline-windows)
  FETCH_CONFIG   set to 0 to skip the config phase
  FETCH_PLUGINS  set to 0 to skip the plugin phase
  HTTPS_PROXY    honored by urllib for a corporate proxy

Destination dirs (auto-detected = Neovim stdpath):
  config:  Windows %LOCALAPPDATA%\\nvim      | unix ~/.config/nvim
  plugins: Windows %LOCALAPPDATA%\\nvim-data\\site\\pack\\manual
           macOS   ~/Library/Application Support/nvim/site/pack/manual
           linux   ~/.local/share/nvim/site/pack/manual

Tree listings are cached under ./.fetch-cache so re-runs don't re-query.
"""

import concurrent.futures as cf
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BINARY_EXT = {
    # images
    "png", "jpg", "jpeg", "gif", "ico", "icns", "webp", "bmp", "tiff", "tif",
    # fonts
    "woff", "woff2", "ttf", "otf", "eot", "fon",
    # compiled / native
    "so", "dll", "dylib", "exe", "bin", "o", "obj", "a", "lib",
    "pyc", "pyo", "class", "wasm",
    # archives
    "jar", "war", "zip", "gz", "tgz", "bz2", "xz", "tar", "7z", "rar", "zst",
    # media / misc blobs
    "pdf", "mp3", "mp4", "mov", "avi", "mkv", "ogg", "wav", "flac",
    "sqlite", "db", "lockb",
}

MAX_FILE_BYTES = 8 * 1024 * 1024   # skip any single blob larger than 8 MB
RAW_WORKERS = 8
UA = "fetch-plugins/1.0 (+neovim offline setup)"

# Plugins we deliberately do NOT install on the locked box.
SKIP = {
    "telescope-fzf-native.nvim",  # needs `make` + a C compiler; telescope's
                                  # built-in Lua sort is fine without it.
}

# ---- Phase 1: your config repo (pulled into stdpath('config')) ----
# Override via env if you fork/rename. CONFIG_REF may be a branch or a
# 40-char commit SHA; branch names are resolved to a commit via the API.
CONFIG_REPO = os.environ.get("CONFIG_REPO", "LukePeltier/neovim-config")
CONFIG_REF = os.environ.get("CONFIG_REF", "offline-windows")
# Top-level repo paths to pull (exact files or directory prefixes).
CONFIG_PATHS = ("init.lua", "plugin", "lua", "snippets",
                "nvim-pack-lock.json", ".stylua.toml")

_TOKEN = None


def http_get(url, accept="application/json"):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Accept", accept)
    if _TOKEN:
        req.add_header("Authorization", f"Bearer {_TOKEN}")
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (403, 429):  # rate limited / forbidden
                wait = 2 ** (attempt + 2)
                print(f"    ! throttled ({e.code}); sleeping {wait}s",
                      file=sys.stderr)
                time.sleep(wait)
                continue
            if e.code == 404:
                raise RuntimeError(f"404 not found: {url}")
            time.sleep(1.5 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET failed after retries: {url}: {last}")


def parse_src(src):
    p = urllib.parse.urlparse(src)
    parts = [x for x in p.path.split("/") if x]
    host = p.netloc.lower()
    owner, repo = parts[0], parts[1].removesuffix(".git")
    return host, owner, repo


def get_tree(host, owner, repo, rev, cache_dir):
    cache = cache_dir / f"{host}_{owner}_{repo}_{rev[:12]}.json"
    if cache.exists():
        return json.loads(cache.read_text())

    if host in ("github.com", "raw.githubusercontent.com"):
        url = (f"https://api.github.com/repos/{owner}/{repo}"
               f"/git/trees/{rev}?recursive=1")
        data = json.loads(http_get(url))
    elif host == "codeberg.org":
        url = (f"https://codeberg.org/api/v1/repos/{owner}/{repo}/git/trees/"
               f"{urllib.parse.quote(rev, safe='')}?recursive=true&per_page=10000")
        raw = json.loads(http_get(url))
        # normalise Gitea shape -> GitHub shape
        data = {"tree": raw.get("tree", []),
                "truncated": bool(raw.get("truncated", False))}
    else:
        raise RuntimeError(f"no tree-fetcher for host: {host}")

    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data))
    return data


def raw_url(host, owner, repo, rev, path):
    if host in ("github.com", "raw.githubusercontent.com"):
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{rev}/{path}"
    if host == "codeberg.org":
        return f"https://codeberg.org/{owner}/{repo}/raw/commit/{rev}/{path}"
    raise RuntimeError(f"no raw-url scheme for host: {host}")


def file_ext(path):
    base = path.rsplit("/", 1)[-1]
    return base.rsplit(".", 1)[-1].lower() if "." in base else ""


def want_file(path, size):
    if not path or path.startswith(".git/"):
        return False
    if file_ext(path) in BINARY_EXT:
        return False
    if size is not None and size > MAX_FILE_BYTES:
        return False
    return True


def is_binary_bytes(b):
    return b"\x00" in b[:8192]


def download_one(args):
    url, dest = args
    data = http_get(url, accept="text/plain")
    if is_binary_bytes(data):
        return None  # refused: looks binary despite extension
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)  # overwrite so updates take effect
    return 1


def default_config_dest():
    """stdpath('config') per OS."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return Path(base) / "nvim"
    return Path.home() / ".config" / "nvim"


def resolve_commit(owner, repo, ref):
    """ref = full 40-char commit SHA (used as-is) or a branch name (resolved)."""
    if len(ref) == 40 and all(c in "0123456789abcdefABCDEF" for c in ref):
        return ref
    url = (f"https://api.github.com/repos/{owner}/{repo}/branches/"
           f"{urllib.parse.quote(ref, safe='')}")
    data = json.loads(http_get(url))
    return data["commit"]["sha"]


def path_matches_config(path):
    for prefix in CONFIG_PATHS:
        pfx = prefix.rstrip("/")
        if path == pfx or path.startswith(pfx + "/"):
            return True
    return False


def fetch_config(dest, cache_dir):
    owner, _, repo = CONFIG_REPO.partition("/")
    if not repo:
        raise RuntimeError(f"bad CONFIG_REPO: {CONFIG_REPO!r}")
    commit = resolve_commit(owner, repo, CONFIG_REF)

    marker = cache_dir / f"config_{owner}_{repo}_commit.txt"
    if marker.exists() and marker.read_text().strip() == commit:
        print(f"  = config: already up to date @ {commit[:8]}")
        return

    tree = get_tree("github.com", owner, repo, commit, cache_dir)
    if tree.get("truncated"):
        print("  ! config tree truncated; some files may be missed",
              file=sys.stderr)
    jobs = []
    for entry in tree.get("tree", []):
        if entry.get("type") != "blob":
            continue
        path = entry.get("path", "")
        if not path_matches_config(path) or not want_file(path, entry.get("size")):
            continue
        jobs.append((raw_url("github.com", owner, repo, commit, path),
                     dest / path))
    got = 0
    with cf.ThreadPoolExecutor(max_workers=RAW_WORKERS) as ex:
        for res in ex.map(download_one, jobs):
            if res:
                got += 1
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(commit)
    print(f"  + config: {got} files written @ {commit[:8]}")


def resolve_lock(config_dest):
    for cand in (Path("nvim-pack-lock.json"), config_dest / "nvim-pack-lock.json"):
        if cand.exists():
            return cand
    return None


def fetch_plugin(name, spec, dest_base, cache_dir):
    if name in SKIP:
        print(f"  - {name}: skipped (in SKIP list)")
        return
    rev = spec.get("rev")
    src = spec.get("src")
    if not (rev and src):
        print(f"  - {name}: no rev/src in lock, skipped")
        return

    host, owner, repo = parse_src(src)
    plugin_dir = dest_base / "start" / name
    marker = plugin_dir / ".fetched_rev"

    if marker.exists() and marker.read_text().strip() == rev and any(plugin_dir.iterdir()):
        print(f"  = {name}: already fetched @ {rev[:8]}")
        return

    try:
        tree = get_tree(host, owner, repo, rev, cache_dir)
    except Exception as e:
        print(f"  ! {name}: tree fetch failed: {e}", file=sys.stderr)
        return
    if tree.get("truncated"):
        print(f"  ! {name}: tree truncated; some files may be missed",
              file=sys.stderr)

    jobs = []
    for entry in tree.get("tree", []):
        if entry.get("type") != "blob":
            continue
        path = entry.get("path", "")
        if not want_file(path, entry.get("size")):
            continue
        jobs.append((raw_url(host, owner, repo, rev, path),
                     plugin_dir / path))

    got = 0
    with cf.ThreadPoolExecutor(max_workers=RAW_WORKERS) as ex:
        for res in ex.map(download_one, jobs):
            if res:
                got += 1
    marker.write_text(rev)
    print(f"  + {name}: {got} files written ({owner}/{repo}@{rev[:8]})")


def default_dest():
    """stdpath('data')/site/pack/manual — a default 'packpath' entry on every OS."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return Path(base) / "nvim-data" / "site" / "pack" / "manual"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "nvim" / "site" / "pack" / "manual"
    return Path.home() / ".local" / "share" / "nvim" / "site" / "pack" / "manual"


def main():
    global _TOKEN
    _TOKEN = os.environ.get("GITHUB_TOKEN") or None
    if not _TOKEN:
        print("note: GITHUB_TOKEN not set — api.github.com allows ~60 req/hour.",
              file=sys.stderr)
    cache_dir = Path(".fetch-cache")
    cache_dir.mkdir(parents=True, exist_ok=True)

    do_config = os.environ.get("FETCH_CONFIG", "1") not in ("0", "false", "")
    do_plugins = os.environ.get("FETCH_PLUGINS", "1") not in ("0", "false", "")

    # Phase 1: your config -> stdpath('config')
    config_dest = default_config_dest()
    if do_config:
        print(f"\n== Config  {CONFIG_REPO}@{CONFIG_REF} -> {config_dest} ==")
        try:
            fetch_config(config_dest, cache_dir)
        except Exception as e:
            print(f"  ! config fetch failed: {e}", file=sys.stderr)

    # Phase 2: plugins -> stdpath('data')/site/pack/manual (needs the lock)
    if do_plugins:
        lock = resolve_lock(config_dest)
        if lock is None:
            print("No nvim-pack-lock.json found (in CWD or config dir); "
                  "skipping plugins.", file=sys.stderr)
        else:
            dest = default_dest()
            dest.mkdir(parents=True, exist_ok=True)
            plugins = json.loads(lock.read_text()).get("plugins", {})
            print(f"\n== Plugins  {len(plugins)} -> {dest / 'start'} ==")
            for name in sorted(plugins):
                fetch_plugin(name, plugins[name], dest, cache_dir)

    print("\nDone.")


if __name__ == "__main__":
    main()
