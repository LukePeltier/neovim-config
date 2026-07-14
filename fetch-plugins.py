#!/usr/bin/env python3
"""
fetch-plugins.py — assemble Neovim plugins from nvim-pack-lock.json
using ONLY plain-text / JSON endpoints. No git clone, no binary downloads.

Reachability required on the target machine:
  * api.github.com            (repo file-tree listing, returned as JSON)
  * raw.githubusercontent.com (raw file contents, plain text)
  * codeberg.org + /api/v1    (only because you use andyg/leap.nvim)

Each plugin's source is reassembled into:
  <dest>/start/<plugin-name>/<files...>
which Neovim loads natively (no plugin manager needed).

Usage:
  GITHUB_TOKEN=ghp_xxx  python3 fetch-plugins.py [LOCK] [DEST]

  LOCK  defaults to ./nvim-pack-lock.json
  DEST  defaults to Neovim's site pack dir for your OS:
           Windows: %LOCALAPPDATA%\\nvim-data\\site\\pack\\manual
           macOS:   ~/Library/Application Support/nvim/site/pack/manual
           Linux:   ~/.local/share/nvim/site/pack/manual

Set GITHUB_TOKEN (any classic PAT with public-read scope, or
`gh auth token`) to lift api.github.com from 60 -> 5000 req/hour.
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
    if dest.exists() and dest.stat().st_size > 0:
        return 0  # already present (resume-safe)
    data = http_get(url, accept="text/plain")
    if is_binary_bytes(data):
        return None  # refused: looks binary despite extension
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return 1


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
    args = sys.argv[1:]
    lock = Path(args[0] if len(args) > 0 else "nvim-pack-lock.json")
    dest = Path(args[1]) if len(args) > 1 else default_dest()
    cache_dir = Path(".fetch-cache")

    _TOKEN = os.environ.get("GITHUB_TOKEN") or None
    if not _TOKEN:
        print("note: GITHUB_TOKEN not set — api.github.com allows ~60 req/hour.",
              file=sys.stderr)

    data = json.loads(lock.read_text())
    plugins = data.get("plugins", data)
    dest.mkdir(parents=True, exist_ok=True)
    print(f"Fetching {len(plugins)} plugins -> {dest/'start'}")
    for name in sorted(plugins):
        fetch_plugin(name, plugins[name], dest, cache_dir)
    print("\nDone. Add this to your rtp implicitly — Neovim auto-loads")
    print(f"everything under {dest}/start . No plugin manager required.")


if __name__ == "__main__":
    main()
