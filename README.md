# neovim-config — `offline-windows` branch

> **This is a long-lived variant branch. Do not merge it into `main`.**
> Changes flow one way: `main` → `offline-windows`, adapted to the
> constraints below.

## Use case

Run this Neovim setup in **restricted environments**, typically Windows with
a pinned Neovim version, where the normal plugin workflow (`vim.pack` / git
clone / build steps / binary downloads) isn't available.

## Assumed constraints

| Channel | Assumption | Notes |
|---|---|---|
| `git clone` | ❌ Unavailable | Plugins are fetched file-by-file instead. |
| `raw.githubusercontent.com` | ✅ Reachable | All plugin/config files are pulled from here. |
| `api.github.com` | Optional | Not required — fetch uses the pre-built `manifest.json`. |
| Other forges (Codeberg, …) | ❌ Assume unreachable | Plugins hosted elsewhere are repointed to a GitHub mirror **at a pinned rev** (e.g. leap.nvim → `ggandor/leap.nvim@c5f6336`; that mirror's `main` was later emptied). |
| Binary downloads | ❌ Unavailable | Only text files are fetched. |
| Some script file types (`.py`, `.sh`, `.js`, `.c`, …) | ⚠️ May be refused | `fetch-plugins.py` skips them; they aren't Neovim runtime files. |
| npm / PyPI | ✅ Available (possibly via a mirror) | Very recent releases may not be available yet; pin an older version if an install fails. Packages whose `postinstall` downloads binaries will fail. |
| C / Rust / Go toolchains | ❌ None | Nothing can be compiled. |
| Neovim | 📌 Pinned version | Only its built-in treesitter parsers are available. |

## Consequences (design rules for this branch)

- **No plugin manager.** Plugins live in
  `%LOCALAPPDATA%\nvim-data\site\pack\manual\start\` and load natively;
  `init.lua` has no `vim.pack.add` or `PackChanged` build hooks.
- **No compiled plugin components.** blink.cmp uses its Lua fuzzy matcher;
  `telescope-fzf-native` and `nvim-dbee` are skipped; treesitter is limited to
  parsers built into Neovim.
- **External tools come only from pip / npm.** Language servers, formatters and
  `rg` (via `@vscode/ripgrep`) must be installable as packages.
- **Every non-GitHub plugin source must have a GitHub mirror.**
- **Python-focused, trimmed plugin set.** Plugins for other contexts (web/JS,
  databases, Java, Mason, tmux, AI) are listed in `EXCLUDE` in
  `build-manifest.py`; the lockfile itself stays identical to `main`.

## Workflow

- **Install/update:** see [OFFLINE_SETUP.md](OFFLINE_SETUP.md)
  (one script: `fetch-plugins.py`).
- **Maintain (on an unrestricted machine):** after changing config or
  `nvim-pack-lock.json`, commit, run `build-manifest.py` to regenerate
  `manifest.json` (it exits non-zero if any plugin ends up with no runtime
  files), commit that, and push. The fetch script reads from the **GitHub
  mirror** of this repo, so the push has to reach GitHub.
