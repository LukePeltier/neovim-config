# Replicating this config on the offline Windows box

This branch (`offline-windows`) lets you bring up your **entire** Neovim setup
on a machine where **`git clone` to GitHub is blocked and binaries can't be
downloaded, but plain text/JSON and your `npm`/`pip` proxies work.**

See [README.md](README.md) for the full list of environment restrictions.

It assumes Python + Node are installed and you can reach
`raw.githubusercontent.com` (the only host the fetch script needs).

## TL;DR — what works, what doesn't

| Area | Status |
|---|---|
| Your **config** (init.lua, plugin/, lua/, snippets/) | ✅ Pulled as text |
| Plugin **source** (all ~60 plugins) | ✅ Pulled as text |
| `blink.cmp` completion | ✅ `fuzzy.implementation = 'lua'` (no Rust) |
| `telescope` | ✅ `fzf-native` dropped; Lua sort works |
| **JS tooling** (TS/Svelte/Tailwind/CSS/ESLint/Prettier) | ✅ `npm i -g …` |
| **Python tooling** (ruff) | ✅ `pip install ruff` |
| Other LSPs (lua_ls, gopls, rust-analyzer, clangd, php, …) | ❌ Prebuilt binaries (skipped) |
| **Treesitter parsers** | ⚠️ Builtin ones only — see §3 |
| `nvim-dbee` DB browser | ❌ Needs the native `dbee` binary |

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
  "https://raw.githubusercontent.com/LukePeltier/neovim-config/offline-windows/fetch-plugins.py" `
  -OutFile fetch-plugins.py
python fetch-plugins.py
```
```cmd
:: cmd.exe (or use curl.exe, shipped with Windows 10+)
curl.exe -L -o fetch-plugins.py https://raw.githubusercontent.com/LukePeltier/neovim-config/offline-windows/fetch-plugins.py
python fetch-plugins.py
```

No token or API access needed: file lists come from `manifest.json`
(auto-downloaded next to the script), and every file is a raw download.

This:
1. Pulls `offline-windows` from `LukePeltier/neovim-config` → `%LOCALAPPDATA%\nvim\`
2. Pulls all plugins from the lockfile → `%LOCALAPPDATA%\nvim-data\site\pack\manual\start\`

Neovim auto-loads both; no plugin manager or `vim.pack.add` needed.

> **Corporate proxy?** Point Python at it first:
> `$env:HTTPS_PROXY = "http://your-proxy:port"` (urllib honors it).
>
> **Want a different branch/commit?** `set CONFIG_REF=main` (or a 40-char SHA).
> **Only need one phase?** `FETCH_CONFIG=0` or `FETCH_PLUGINS=0`.
> **Blocked extensions?** The script auto-skips script/executable extensions
> (`.py`, `.sh`, `.js`, `.c`, …) your filter refuses — they're never runtime
> files. Override with `BLOCKED_EXTS="py,sh"`. One blocked file won't abort the run.

## 2. JS + Python tooling via your proxies

> **Nexus 14-day rule:** the mirrors only serve versions at least 14 days old.
> If an install fails on a fresh release, pin the previous version
> (`npm i -g pkg@x.y.z`, `pip install pkg==x.y.z`).

```powershell
npm install -g `
  typescript `
  typescript-language-server `
  vscode-langservers-extracted `   # cssls, jsonls, eslint, html
  prettier `
  prettierd `
  svelte-language-server `
  @tailwindcss/language-server `
  bash-language-server `
  @vscode/ripgrep            # bundles rg.exe; no postinstall download

pip install ruff
# pip install ty          # only if your PyPI mirror serves astral-sh/ty
```

**Telescope needs a finder/grepper, but you can't download `fd`/`rg` `.exe`s
directly.** `@vscode/ripgrep` solves it: it ships the real `rg.exe` *bundled
inside the npm package* (platform sub-package, no install script), so it comes
through your npm proxy like any package. `plugin/opt.lua` auto-adds its folder
to `PATH` on Windows, and telescope then uses `rg` for **both** `find_files`
(`rg --files`) and `live_grep` — so you do **not** need `fd`. (spectre uses `rg`
too.)

`nvim-lspconfig`, `conform`, and `nvim-lint` call these by name, so once npm/pip
put them on `PATH` everything works (npm `.cmd` shims / pip `Scripts\` found via
`PATHEXT`). For ruff on `.py`, add to `plugin/editing.lua` if you want lint+format:

```lua
-- in conform formatters_by_ft:
python = { 'ruff' },
-- in lint.linters_by_ft:
python = { 'ruff' },
```

## 3. Treesitter reality (the one real compromise)

Parsers are compiled `.dll`/`.so`; with no C compiler you can't build them and
binaries can't come in. Neovim ships a few **compiled into the binary**, which
work with zero setup:

`lua`, `vim`, `vimdoc`, `query`, `c`, `markdown`, `markdown_inline`
(and `regex` on 0.11+).

Everything else (bash, python, javascript, typescript, tsx, json, yaml, html,
toml, …) has **no parser** here. Those files fall back to regex highlighting,
and TS folding/textobjects (`[f`/`]f`) no-op for them — your `foldexpr()`
returns `'0'` when no parser exists, so it degrades cleanly. `render-markdown`
keeps working (markdown parser is builtin).

**Advanced (only with a staging machine that has internet + a compiler):**
build/download parser binaries there, base64-encode them (base64 is *text*, so
it passes the binary filter), transfer, decode on the box into
`%LOCALAPPDATA%\nvim-data\site\parser\<lang>.so`.

## 4. What this branch already changed (reference)

- **`init.lua`** — removed `vim.pack.add {…}` + `PackChanged` build hooks; `pcall`-guarded `packadd nvim.difftool`.
- **`plugin/00-colorscheme.lua`** (new) — colorscheme moved here (native packs join rtp only *after* `init.lua`).
- **`plugin/lsp.lua`** — blink `fuzzy = 'lua'`; Mason `pcall`-wrapped; explicit `vim.lsp.enable { ts_ls, svelte, tailwindcss, cssls, jsonls, eslint, bashls, html, ruff }`.
- **`lua/luke/telescope.lua`** — dropped the `fzf` extension.
- **`plugin/treesitter.lua`** — `ensure_installed = {}`.
- **`plugin/opt.lua`** — on win32, prepends the `@vscode/ripgrep` `bin` dir to `PATH`.
- **`nvim-pack-lock.json`** — leap.nvim repointed from Codeberg to its GitHub mirror `ggandor/leap.nvim`, pinned to `c5f6336` (the mirror's `main` is now an empty stub).
- **`fetch-plugins.py`** — raw-only fetch of config + plugins driven by `manifest.json`; skips `telescope-fzf-native.nvim` and `nvim-dbee`; skips blocked extensions; OS-aware destinations.
- **`build-manifest.py`** — run on a normal machine to regenerate `manifest.json` (uses the GitHub API; `GITHUB_TOKEN` optional there).

## 5. Verify

```vim
:checkhealth
:lua print(vim.inspect(vim.lsp.get_clients()))     " TS / ruff attached?
:messages
```

Open a `.ts` and a `.py`: `gd` jumps to definitions, format-on-save runs
(prettier / ruff), `:Telescope` works, completion pops via Lua fuzzy.

---

## Linux / macOS

Same one-script flow. Destinations auto-detect (`~/.config/nvim` for config,
`~/.local/share/nvim/site/pack/manual` / `~/Library/.../nvim/...` for plugins).
Use `python3` instead of `python`.
