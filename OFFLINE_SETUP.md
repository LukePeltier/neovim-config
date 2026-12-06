# Replicating this config in a restricted environment

This branch (`offline-windows`) lets you bring up your **entire** Neovim setup
on a machine where **`git clone` to GitHub is blocked and binaries can't be
downloaded, but plain text/JSON and `npm`/`pip` work.**

See [README.md](README.md) for the full list of assumed constraints.

It assumes Python + Node are installed and you can reach
`raw.githubusercontent.com` (the only host the fetch script needs).

## TL;DR — what works, what doesn't

| Area | Status |
|---|---|
| Your **config** (init.lua, plugin/, lua/, snippets/) | ✅ Pulled as text |
| Plugin **source** (~42 plugins; see `EXCLUDE` in `build-manifest.py`) | ✅ Pulled as text |
| `blink.cmp` completion | ✅ `fuzzy.implementation = 'lua'` (no Rust) |
| `telescope` | ✅ `fzf-native` dropped; Lua sort works |
| **Python tooling** (ruff + ty) | ✅ `pip install ruff ty` |
| JSON / HTML / bash servers, `rg` | ✅ `npm i -g …` |
| Other LSPs (lua_ls, gopls, rust-analyzer, clangd, php, …) | ❌ Prebuilt binaries (skipped) |
| **Treesitter parsers** | ⚠️ Builtin ones only — see §3 |
| Web/JS, databases, Java, Mason, tmux, AI | ➖ Not shipped (not needed here) |

---

## Where things land on Windows (two separate dirs)

```
%LOCALAPPDATA%\nvim\                     <- CONFIG  (init.lua, plugin\, lua\, snippets\)
%LOCALAPPDATA%\nvim-data\site\pack\manual\start\<plugin>   <- PLUGINS
```

The fetcher writes both for you — you don't manage paths by hand.

---

## 1. One-script bootstrap

Grab the single script (it's text) and run it. It pulls your config **and**
every plugin:

```powershell
# PowerShell
Invoke-WebRequest -Uri `
  "https://raw.githubusercontent.com/LukePeltier/neovim-config/offline-windows/fetch-plugins.txt" `
  -OutFile fetch-plugins.txt
python fetch-plugins.txt
```
```cmd
:: cmd.exe (or use curl.exe, shipped with Windows 10+)
curl.exe -L -o fetch-plugins.txt https://raw.githubusercontent.com/LukePeltier/neovim-config/offline-windows/fetch-plugins.txt
python fetch-plugins.txt
```

`fetch-plugins.txt` is an identical copy of `fetch-plugins.py` (kept in sync by
`build-manifest.py`), published as `.txt` in case `.py` downloads are refused.

No token or API access needed: file lists come from `manifest.json`
(auto-downloaded next to the script), and every file is a raw download.

This:
1. Pulls `offline-windows` from `LukePeltier/neovim-config` → `%LOCALAPPDATA%\nvim\`
2. Pulls all plugins from the lockfile → `%LOCALAPPDATA%\nvim-data\site\pack\manual\start\`

Neovim auto-loads both; no plugin manager or `vim.pack.add` needed.

> **Behind a proxy?** Point Python at it first:
> `$env:HTTPS_PROXY = "http://your-proxy:port"` (urllib honors it).
>
> **Want a different branch/commit?** `set CONFIG_REF=main` (or a 40-char SHA).
> **Only need one phase?** `FETCH_CONFIG=0` or `FETCH_PLUGINS=0`.
> **Skipped extensions:** the script skips script/source extensions
> (`.py`, `.sh`, `.js`, `.c`, …) — they're never runtime files. Override with `BLOCKED_EXTS="py,sh"`. One blocked file won't abort the run.

## 2. Python + supporting tooling via pip / npm

> If an install fails on a very recent release (e.g. a package mirror that
> lags upstream), pin the previous version
> (`npm i -g pkg@x.y.z`, `pip install pkg==x.y.z`).

```powershell
pip install ruff ty        # ruff: lint + format; ty: types, go-to-definition, hover

npm install -g `
  vscode-langservers-extracted `   # jsonls, html
  bash-language-server `
  @vscode/ripgrep                  # bundles rg.exe; no postinstall download
```

**Telescope needs a finder/grepper.** `@vscode/ripgrep` provides `rg` as a
regular npm package (platform sub-package, no install script). `plugin/opt.lua` auto-adds its folder
to `PATH` on Windows, and telescope then uses `rg` for **both** `find_files`
(`rg --files`) and `live_grep` — so you do **not** need `fd`.

`nvim-lspconfig` and `conform` call these by name, so once pip/npm put them on
`PATH` everything works (npm `.cmd` shims / pip `Scripts\` found via `PATHEXT`).
For Python: the `ruff` and `ty` language servers start automatically, and
conform runs `ruff` (organize imports + format) on save.

## 3. Treesitter reality (the one real compromise)

Parsers are compiled `.dll`/`.so`; without a C compiler they can't be built. Neovim ships a few **compiled into the binary**, which
work with zero setup:

`lua`, `vim`, `vimdoc`, `query`, `c`, `markdown`, `markdown_inline`
(and `regex` on 0.11+).

Everything else (bash, python, javascript, typescript, tsx, json, yaml, html,
toml, …) has **no parser** here. Those files fall back to regex highlighting,
and TS folding/textobjects (`[f`/`]f`) no-op for them — your `foldexpr()`
returns `'0'` when no parser exists, so it degrades cleanly. `render-markdown`
keeps working (markdown parser is builtin).

## 4. What this branch already changed (reference)

- **`init.lua`** — removed `vim.pack.add {…}` + `PackChanged` build hooks; `pcall`-guarded `packadd nvim.difftool`.
- **`plugin/00-colorscheme.lua`** (new) — colorscheme moved here (native packs join rtp only *after* `init.lua`).
- **`plugin/lsp.lua`** — blink `fuzzy = 'lua'`; no Mason, cmp-dbee/dadbod sources or lazydev; explicit `vim.lsp.enable { ruff, ty, jsonls, html, bashls }`.
- **`plugin/editing.lua`** — conform formats Python with ruff; web/C/SQL/etc. formatters, nvim-lint linters, ts-autotag and highlight-colors removed.
- **`plugin/navigation.lua`** — `<C-h/j/k/l>` are plain window moves (no tmux-navigator).
- **`plugin/tools.lua`, `plugin/api.lua`, `plugin/ui.lua`** — 99, dadbod and `:DeeBeeOpen` removed.
- **`lua/luke/telescope.lua`** — dropped the `fzf` extension.
- **`plugin/treesitter.lua`** — `ensure_installed = {}`.
- **`plugin/opt.lua`** — on win32, prepends the `@vscode/ripgrep` `bin` dir to `PATH`.
- **`nvim-pack-lock.json`** — leap.nvim repointed from Codeberg to its GitHub mirror `ggandor/leap.nvim`, pinned to `c5f6336` (the mirror's `main` is now an empty stub).
- **`fetch-plugins.py`** — raw-only fetch of config + plugins driven by `manifest.json`; removes plugin dirs no longer in the manifest (`PRUNE=0` to keep); skips blocked extensions; OS-aware destinations.
- **`build-manifest.py`** — run on a normal machine to regenerate `manifest.json` (uses the GitHub API; `GITHUB_TOKEN` optional there). `EXCLUDE` lists lockfile plugins this branch doesn't ship; the lockfile itself stays in sync with `main`.

## 5. Verify

```vim
:checkhealth
:lua print(vim.inspect(vim.lsp.get_clients()))     " ruff / ty attached?
:messages
```

Open a `.py`: `gd` jumps to definitions (ty), diagnostics show (ruff + ty),
format-on-save runs ruff, `:Telescope` works, completion pops via Lua fuzzy.

---

## Linux / macOS

Same one-script flow. Destinations auto-detect (`~/.config/nvim` for config,
`~/.local/share/nvim/site/pack/manual` / `~/Library/.../nvim/...` for plugins).
Use `python3` instead of `python`.
