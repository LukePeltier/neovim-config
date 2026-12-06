#!/usr/bin/env python3
"""
fetch-plugins.py — bootstrap a full Neovim config + plugins onto a host using
ONLY raw file downloads. No git, no binary downloads, no listing API.

Works from a companion manifest.json (file paths pre-enumerated by
build-manifest.py on a reachable machine). If manifest.json isn't found next
to this script, it is fetched automatically from your config repo over
raw.githubusercontent.com.

Reachability required on the target machine:
  * raw.githubusercontent.com  (file contents, plain text)

(Non-GitHub plugin sources are repointed to GitHub mirrors in the lockfile;
codeberg.org is still supported by raw_url() if ever needed.)

Two phases, both raw-only:
  1. Pull YOUR config (init.lua, plugin/, lua/, snippets/, lock, ...) into
     stdpath('config').
  2. Pull every plugin into stdpath('data')/site/pack/manual/start, where
     Neovim loads it natively.

Usage:
  python fetch-plugins.py                  # do both phases
  FETCH_CONFIG=0  python fetch-plugins.py  # plugins only
  FETCH_PLUGINS=0 python fetch-plugins.py  # config only

Optional env vars:
  CONFIG_REPO     your config repo (default LukePeltier/neovim-config)
  CONFIG_REF      branch/commit the manifest lives at (default offline-windows)
  MANIFEST        path to manifest.json (default ./manifest.json; auto-downloaded)
  CONFIG_DEST     override the config destination dir
  PLUGINS_DEST    override the plugins destination dir
  FETCH_CONFIG / FETCH_PLUGINS   set to 0 to skip a phase
  PRUNE           set to 0 to keep plugin dirs no longer in the manifest
  HTTPS_PROXY     honored by urllib if you're behind a proxy

Destinations (auto-detected = Neovim stdpath):
  config:  Windows %LOCALAPPDATA%\\nvim      | unix ~/.config/nvim
  plugins: Windows %LOCALAPPDATA%\\nvim-data\\site\\pack\\manual
           macOS   ~/Library/Application Support/nvim/site/pack/manual
           linux   ~/.local/share/nvim/site/pack/manual
"""

import concurrent.futures as cf
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG_REPO = os.environ.get("CONFIG_REPO", "LukePeltier/neovim-config")
CONFIG_REF = os.environ.get("CONFIG_REF", "offline-windows")
RAW_WORKERS = 8
UA = "fetch-plugins/1.0 (+neovim offline setup)"

# Plugins we deliberately do NOT install. The manifest already excludes these
# (see EXCLUDE in build-manifest.py); this is a safety net for old manifests.
SKIP = {
    "telescope-fzf-native.nvim",  # needs `make` + a C compiler
    "nvim-dbee",                  # needs the native `dbee` binary
}

# Extensions that may be refused in restricted envs (scripts/sources). For Lua plugins these are
# never runtime files — they're tests, scripts, extras, or build sources — so
# skipping loses nothing functional. Override: BLOCKED_EXTS="py,sh,..."
_BLOCKED_DEFAULT = (
    "py", "pyw", "sh", "bash", "zsh", "fish", "pl", "pm", "rb", "php",
    "phtml", "js", "mjs", "cjs", "bat", "cmd", "com", "ps1", "psm1", "vbs",
    "go", "rs", "c", "h", "cpp", "cxx", "cc", "hpp", "java", "kt", "ts",
    "tsx", "jsx", "tcl", "jar",
)
_env_blocked = {e.strip().lower().lstrip(".")
                for e in os.environ.get("BLOCKED_EXTS", "").split(",") if e.strip()}
BLOCKED_EXTS = _env_blocked or set(_BLOCKED_DEFAULT)


def http_get(url, accept="text/plain"):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Accept", accept)
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                raise RuntimeError(f"404 not found: {url}") from e
            time.sleep(1.5 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET failed after retries: {url}: {last}")


def parse_src(src):
    p = urllib.parse.urlparse(src)
    parts = [x for x in p.path.split("/") if x]
    return p.netloc.lower(), parts[0], parts[1].removesuffix(".git")


def raw_url(host, owner, repo, ref, path):
    if host in ("github.com", "raw.githubusercontent.com"):
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"
    if host == "codeberg.org":
        return f"https://codeberg.org/{owner}/{repo}/raw/commit/{ref}/{path}"
    raise RuntimeError(f"no raw-url scheme for host: {host}")


def is_binary_bytes(b):
    return b"\x00" in b[:8192]


def ext_of(path):
    base = path.rsplit("/", 1)[-1]
    i = base.rfind(".")
    return base[i + 1:].lower() if i > 0 else ""


def download_one(args):
    url, dest = args
    try:
        data = http_get(url)
    except Exception as e:  # noqa: BLE001 -- one bad file must not abort the run
        print(f"     ! {dest.name}: {e}", file=sys.stderr)
        return 0
    if is_binary_bytes(data):
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)  # overwrite so re-runs pick up updates
    return 1


def default_config_dest():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return Path(base) / "nvim"
    return Path.home() / ".config" / "nvim"


def default_dest():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return Path(base) / "nvim-data" / "site" / "pack" / "manual"
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "nvim"
                / "site" / "pack" / "manual")
    return Path.home() / ".local" / "share" / "nvim" / "site" / "pack" / "manual"


def config_dest():
    return Path(os.environ["CONFIG_DEST"]) if os.environ.get("CONFIG_DEST") else default_config_dest()


def plugins_dest():
    return Path(os.environ["PLUGINS_DEST"]) if os.environ.get("PLUGINS_DEST") else default_dest()


def manifest_url():
    owner, _, repo = CONFIG_REPO.partition("/")
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{CONFIG_REF}/manifest.json"


def ensure_manifest():
    path = Path(os.environ.get("MANIFEST", "manifest.json"))
    if path.exists():
        return json.loads(path.read_text()), path
    print(f"manifest.json not found at {path}; downloading {manifest_url()}")
    data = http_get(manifest_url())
    path.write_bytes(data)
    return json.loads(data), path


def run_jobs(jobs, label):
    ok = 0
    with cf.ThreadPoolExecutor(max_workers=RAW_WORKERS) as ex:
        for res in ex.map(download_one, jobs):
            if res:
                ok += 1
    skipped = len(jobs) - ok
    extra = f" ({skipped} skipped/blocked)" if skipped else ""
    print(f"  + {label}: {ok} files{extra}")


def fetch_config(manifest):
    cfg = manifest.get("config", {})
    files = cfg.get("files", [])
    if not files:
        print("  ! config: no files in manifest")
        return
    dest = config_dest()
    owner, _, repo = (cfg.get("repo") or CONFIG_REPO).partition("/")
    host = parse_src("https://github.com/" + owner + "/" + repo)[0]
    ref = cfg.get("sha") or cfg.get("ref") or CONFIG_REF
    jobs = [(raw_url(host, owner, repo, ref, p), dest / p) for p in files]
    print(f"\n== Config  {owner}/{repo}@{str(ref)[:8]} -> {dest} ==")
    run_jobs(jobs, "config")


def prune_plugins(start, wanted):
    """Remove plugin dirs this script installed earlier that the manifest no
    longer lists (otherwise e.g. a dropped plugin keeps loading at startup).
    Only touches direct children of our own pack/manual/start dir."""
    if not start.is_dir():
        return
    for d in sorted(p for p in start.iterdir() if p.is_dir()):
        if d.name not in wanted:
            shutil.rmtree(d)
            print(f"  x {d.name}: removed (no longer in manifest)")


def fetch_plugins(manifest):
    dest = plugins_dest()
    print(f"\n== Plugins -> {dest / 'start'} ==")
    wanted = set(manifest.get("plugins", {})) - SKIP
    if os.environ.get("PRUNE", "1") not in ("0", "false", ""):
        prune_plugins(dest / "start", wanted)
    for name in sorted(manifest.get("plugins", {})):
        if name in SKIP:
            print(f"  - {name}: skipped")
            continue
        spec = manifest["plugins"][name]
        files = spec.get("files", [])
        if not files:
            print(f"  ! {name}: no files in manifest")
            continue
        host, owner, repo = parse_src(spec["src"])
        rev = spec["rev"]
        pdir = dest / "start" / name
        jobs, blocked = [], 0
        for p in files:
            if ext_of(p) in BLOCKED_EXTS:
                blocked += 1
                continue
            jobs.append((raw_url(host, owner, repo, rev, p), pdir / p))
        if blocked:
            print(f"    ({blocked} blocked-ext files skipped)")
        run_jobs(jobs, name)


def main():
    manifest, mpath = ensure_manifest()
    print(f"using manifest: {mpath}")

    do_config = os.environ.get("FETCH_CONFIG", "1") not in ("0", "false", "")
    do_plugins = os.environ.get("FETCH_PLUGINS", "1") not in ("0", "false", "")

    if do_config:
        fetch_config(manifest)
    if do_plugins:
        fetch_plugins(manifest)

    print("\nDone.")


if __name__ == "__main__":
    main()
