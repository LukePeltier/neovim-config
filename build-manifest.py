#!/usr/bin/env python3
"""
build-manifest.py — enumerate every file in every plugin (and in your config
repo) at its pinned rev, and write manifest.json.

Run this on a machine that CAN reach api.github.com (and codeberg.org). The
offline box then runs fetch-plugins.py together with manifest.json and needs
only raw.githubusercontent.com — no listing API at all.

  GITHUB_TOKEN=$(gh auth token) python3 build-manifest.py
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

CONFIG_REPO = os.environ.get("CONFIG_REPO", "LukePeltier/neovim-config")
CONFIG_REF = os.environ.get("CONFIG_REF", "offline-windows")
CONFIG_PATHS = ("init.lua", "plugin", "lua", "snippets",
                "nvim-pack-lock.json", ".stylua.toml")

BINARY_EXT = {
    "png", "jpg", "jpeg", "gif", "ico", "icns", "webp", "bmp", "tiff", "tif",
    "woff", "woff2", "ttf", "otf", "eot", "fon",
    "so", "dll", "dylib", "exe", "bin", "o", "obj", "a", "lib",
    "pyc", "pyo", "class", "wasm",
    "jar", "war", "zip", "gz", "tgz", "bz2", "xz", "tar", "7z", "rar", "zst",
    "pdf", "mp3", "mp4", "mov", "avi", "mkv", "ogg", "wav", "flac",
    "sqlite", "db", "lockb",
}
MAX_FILE_BYTES = 8 * 1024 * 1024
UA = "build-manifest/1.0"

# Non-runtime directories to omit from the manifest (keeps it lean and avoids
# shipping test/script files that restricted envs may refuse).
PRUNE_DIRS = ("tests", "test", "spec", "scripts", "benchmarks",
              "demo", ".github", "docs", "scratch")


def pruned(path):
    names = set(PRUNE_DIRS)
    return any(seg in names for seg in path.split("/")[:-1])


def token():
    return (os.environ.get("GITHUB_TOKEN")
            or subprocess.check_output(["gh", "auth", "token"]).decode().strip())


def get(url):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if "github.com" in url:  # don't send the GitHub token to other forges
        headers["Authorization"] = f"Bearer {token()}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def parse_src(src):
    p = urllib.parse.urlparse(src)
    parts = [x for x in p.path.split("/") if x]
    return p.netloc.lower(), parts[0], parts[1].removesuffix(".git")


def want(path, size):
    if not path or path.startswith(".git/"):
        return False
    ext = path.rsplit("/", 1)[-1]
    ext = ext.rsplit(".", 1)[-1].lower() if "." in ext else ""
    if ext in BINARY_EXT:
        return False
    if size is not None and size > MAX_FILE_BYTES:
        return False
    return True


def matches_config(path):
    for prefix in CONFIG_PATHS:
        pfx = prefix.rstrip("/")
        if path == pfx or path.startswith(pfx + "/"):
            return True
    return False


def tree_for(host, owner, repo, sha):
    if host in ("github.com", "raw.githubusercontent.com"):
        url = (f"https://api.github.com/repos/{owner}/{repo}"
               f"/git/trees/{sha}?recursive=1")
        return json.loads(get(url)).get("tree", [])
    if host == "codeberg.org":
        url = (f"https://codeberg.org/api/v1/repos/{owner}/{repo}/git/trees/"
               f"{urllib.parse.quote(sha, safe='')}?recursive=true&per_page=10000")
        return json.loads(get(url)).get("tree", [])
    raise RuntimeError(f"no tree fetcher for {host}")


# Plugins in the lockfile that this branch does not ship. The lockfile stays in
# sync with main (easier merges); exclusions live here.
EXCLUDE = {
    # can't work without native code
    "telescope-fzf-native.nvim": "needs make + a C compiler",
    "nvim-dbee": "needs the native dbee binary",
    # not needed in restricted envs (Python-focused)
    "cmp-dbee": "database",
    "blink.compat": "only used for cmp-dbee",
    "vim-dadbod": "database",
    "vim-dadbod-ui": "database",
    "vim-dadbod-completion": "database",
    "nvim-ts-autotag": "web",
    "nvim-highlight-colors": "web",
    "nvim-java": "java",
    "lazydev.nvim": "lua config editing",
    "luvit-meta": "lua config editing",
    "vim-tmux-navigator": "no tmux",
    "mason.nvim": "can't install anything",
    "mason-lspconfig.nvim": "can't install anything",
    "mason-tool-installer.nvim": "can't install anything",
    "99": "no AI CLI",
    "nvim-spectre": "replace needs sed",
}


def resolve_branch(owner, repo, branch):
    url = f"https://api.github.com/repos/{owner}/{repo}/branches/{urllib.parse.quote(branch, safe='')}"
    return json.loads(get(url))["commit"]["sha"]


# Plugins whose lock source lives on a forge restricted envs may not reach;
# force them to a GitHub mirror so they can be fetched via raw.githubusercontent.com. Value is
# ("owner/repo", rev). Always pin an explicit rev: mirrors of moved projects can
# be emptied at any time, so tracking their default branch is unsafe.
GITHUB_OVERRIDES = {
    # Primary src is codeberg.org/andyg/leap.nvim. The GitHub mirror's main was
    # wiped on 2026-10-05 ("nuke it from orbit", 3 files left); c5f6336 is the
    # last full tree still reachable on GitHub.
    "leap.nvim": ("ggandor/leap.nvim", "c5f6336003baa7433bf2478d8026ae09e14b74f9"),
}

# Sanity check: a usable plugin has at least one file in a runtime dir.
RUNTIME_DIRS = ("lua", "plugin", "autoload", "ftplugin", "syntax",
                "colors", "after", "queries", "snippets",
                "library")  # library/: type-def plugins like luvit-meta


def has_runtime(files):
    return any(f.split("/", 1)[0] in RUNTIME_DIRS for f in files if "/" in f)


def sync_txt_copy():
    """Publish fetch-plugins.py as fetch-plugins.txt: some restricted envs
    refuse downloads by extension (.py), and Python runs a .txt just fine."""
    src = open("fetch-plugins.py", encoding="utf-8").read()
    with open("fetch-plugins.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write(src)


def main():
    sync_txt_copy()
    lock = json.load(open("nvim-pack-lock.json"))["plugins"]
    manifest = {"config": {}, "plugins": {}}

    # config
    cowner, _, crepo = CONFIG_REPO.partition("/")
    csha = resolve_branch(cowner, crepo, CONFIG_REF)
    cfiles = [e["path"] for e in tree_for("github.com", cowner, crepo, csha)
              if e.get("type") == "blob" and matches_config(e["path"])
              and want(e["path"], e.get("size"))]
    manifest["config"] = {"repo": CONFIG_REPO, "ref": CONFIG_REF,
                          "sha": csha, "files": cfiles}
    print(f"config: {len(cfiles)} files @ {csha[:8]}")

    # plugins
    total = 0
    suspicious = []
    for name in sorted(lock):
        if name in EXCLUDE:
            print(f"  - {name}: excluded ({EXCLUDE[name]})")
            continue
        spec = lock[name]
        if name in GITHUB_OVERRIDES:
            gh, rev = GITHUB_OVERRIDES[name]
            owner, repo = gh.split("/")
            host = "github.com"
            src = f"https://github.com/{gh}"
        else:
            host, owner, repo = parse_src(spec["src"])
            src, rev = spec["src"], spec["rev"]
        try:
            files = [e["path"] for e in tree_for(host, owner, repo, rev)
                     if e.get("type") == "blob"
                     and want(e["path"], e.get("size"))
                     and not pruned(e["path"])]
        except Exception as e:
            print(f"  ! {name}: {e}", file=sys.stderr)
            files = []
        manifest["plugins"][name] = {"src": src, "rev": rev, "files": files}
        total += len(files)
        print(f"  {name}: {len(files)} files")
        if not has_runtime(files):
            suspicious.append(f"{name} ({len(files)} files)")

    json.dump(manifest, open("manifest.json", "w"), indent=None, separators=(",", ":"))
    size = os.path.getsize("manifest.json")
    print(f"\nplugins: {len(manifest['plugins'])} | total plugin files: {total} | "
          f"manifest.json: {size} bytes ({size/1024:.0f} KB)")
    if suspicious:
        print("\nWARNING: plugins with no runtime files (check before committing):\n  "
              + "\n  ".join(suspicious), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
