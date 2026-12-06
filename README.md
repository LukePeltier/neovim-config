# neovim-config — `offline-windows` branch

> **This is a long-lived variant branch. Do not merge it into `main`.**
> Changes flow one way: `main` → `offline-windows`, adapted to the
> restrictions below.

## Use case

Run my Neovim setup inside a **corporate Windows VDI** with a **pinned
Neovim version**, where normal plugin installation (`vim.pack` / git clone /
build steps / binary downloads) is impossible.

## Environment restrictions

| Channel | Status | Notes |
|---|---|---|
| `git clone` from github.com | ❌ Blocked | Browsing github.com in a browser works; cloning doesn't. |
| `raw.githubusercontent.com` | ✅ Allowed | All plugin/config files are pulled from here. |
| `api.github.com` | ✅ Allowed | Not required — fetch uses the pre-built `manifest.json` (avoids the 60 req/hr unauthenticated limit). |
| codeberg.org and other forges | ❌ Assume blocked | Plugins hosted elsewhere must be repointed to a GitHub mirror **at a pinned rev** (e.g. leap.nvim → `ggandor/leap.nvim@c5f6336`; that mirror's `main` was later emptied). |
| Binary downloads (`.exe`, `.zip`, `.dll`, archives, …) | ❌ Blocked | Detected by content, so renaming doesn't help. |
| Plain-text files | ✅ Allowed | — |
| "Script" extensions (`.py`, `.sh`, `.js`, `.c`, …) | ❌ Blocked by **extension** | The same text content with a `.txt` extension passes. `fetch-plugins.py` skips these (they aren't Neovim runtime files). |
| npm registry (Nexus mirror) | ✅ Allowed | Package versions must be **≥ 14 days old**. Packages whose `postinstall` downloads from GitHub releases will fail. |
| PyPI (Nexus mirror) | ✅ Allowed | Same **≥ 14 days** rule. |
| C / Rust / Go toolchains | ❌ None | No `make`, `cc`, `cargo`, `go`. Nothing can be compiled. |
| Neovim | 📌 Pinned version | Can't upgrade; only its built-in treesitter parsers are available. |

## Consequences (design rules for this branch)

- **No plugin manager.** Plugins live in
  `%LOCALAPPDATA%\nvim-data\site\pack\manual\start\` and load natively;
  `init.lua` has no `vim.pack.add` or `PackChanged` build hooks.
- **No compiled plugin components.** blink.cmp uses its Lua fuzzy matcher;
  `telescope-fzf-native` and `nvim-dbee` are skipped; treesitter is limited to
  parsers built into Neovim.
- **External tools come only from npm / pip.** Language servers, formatters and
  even `rg` (via `@vscode/ripgrep`, which bundles `rg.exe` in the package) must
  be installable from the mirrors. Mason is present but can't install anything.
- **Every non-GitHub plugin source must have a GitHub mirror.**
- **Pin npm/pip versions that are at least 14 days old.**

## Workflow

- **Install/update on the VDI:** see [OFFLINE_SETUP.md](OFFLINE_SETUP.md)
  (one script: `fetch-plugins.py`).
- **Maintain (on a normal machine):** after changing config or
  `nvim-pack-lock.json`, commit, run `build-manifest.py` to regenerate
  `manifest.json` (it exits non-zero if any plugin ends up with no runtime
  files), commit that, and push. The VDI pulls from the **GitHub
  mirror** of this repo, so the push has to reach GitHub.
