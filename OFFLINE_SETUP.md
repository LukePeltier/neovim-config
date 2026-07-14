# Replicating this config on the offline Windows box

This branch (`offline-windows`) is a ready-to-copy variant of the config for a
machine where **`git clone` to GitHub is blocked, binaries can't be downloaded,
but plain text/JSON and your `npm`/`pip` proxies work.**

It assumes Python + Node are installed, and that you can reach:
`api.github.com`, `raw.githubusercontent.com`, `codeberg.org` (+ its `/api/v1`).

## TL;DR — what works, what doesn't

| Area | Status |
|---|---|
| Plugin **source** (all ~60 plugins) | ✅ Text via `fetch-plugins.py` |
| `blink.cmp` completion | ✅ `fuzzy.implementation = 'lua'` (no Rust) |
| `telescope` | ✅ `fzf-native` dropped; Lua sort works |
| `LuaSnip` snippets | ✅ `jsregexp` build skipped; Lua fallback fine |
| **JS tooling** (TS/Svelte/Tailwind/CSS/ESLint/Prettier) | ✅ `npm i -g …` |
| **Python tooling** (ruff) | ✅ `pip install ruff` |
| Other LSPs (lua_ls, gopls, rust-analyzer, clangd, php, …) | ❌ Prebuilt binaries (skipped) |
| **Treesitter parsers** | ⚠️ Builtin ones only — see §4 |
| `nvim-dbee` DB browser | ❌ Needs the native `dbee` binary |

---

## Where things live on Windows

Neovim uses two separate directories — don't mix them up:

```
%LOCALAPPDATA%\nvim\                     <- CONFIG (stdpath('config'))
    init.lua
    plugin\*.lua
    lua\...
    snippets\...

%LOCALAPPDATA%\nvim-data\site\pack\manual\start\<plugin>   <- PLUGINS (stdpath('data'))
```

i.e. `C:\Users\<you>\AppData\Local\nvim\` and `...\nvim-data\site\pack\manual\start\`.

---

## 1. Put the config in place

Copy this branch's `init.lua`, `plugin\`, `lua\`, and `snippets\` into
`%LOCALAPPDATA%\nvim\`. (Ignore `helix\` — that's for the Helix editor.)

The config edits for offline use are **already applied on this branch** (see §5).

## 2. Fetch the plugins (text only)

From any folder that contains `nvim-pack-lock.json` and `fetch-plugins.py`:

```powershell
# PowerShell
$env:GITHUB_TOKEN = "ghp_xxx"      # optional; lifts api limit 60 -> 5000/hr
python fetch-plugins.py
```
```cmd
:: cmd.exe
set GITHUB_TOKEN=ghp_xxx && python fetch-plugins.py
```

It writes every plugin into `%LOCALAPPDATA%\nvim-data\site\pack\manual\start\`.
Neovim auto-loads anything in `…\pack\manual\start\` — **no plugin manager
required.** Tree lookups are cached in `.\.fetch-cache` so re-runs are cheap.

> If `api.github.com` / `raw.githubusercontent.com` must go through your
> corporate proxy, point Python at it first:
> `$env:HTTPS_PROXY = "http://your-proxy:port"` (urllib honours it).

## 3. Install JS + Python tooling via your proxies

```powershell
npm install -g `
  typescript `
  typescript-language-server `
  vscode-langservers-extracted `   # cssls, jsonls, eslint, html
  prettier `
  prettierd `
  svelte-language-server `
  @tailwindcss/language-server `
  bash-language-server

pip install ruff
# pip install ty          # only if your PyPI mirror serves astral-sh/ty
```

`nvim-lspconfig`, `conform`, and `nvim-lint` call these by name, so once npm/pip
have put them on `PATH` everything works. (npm global `.cmd` shims and pip's
`Scripts\` dir are both found via `PATHEXT`.)

For ruff on `.py`, add to `plugin/editing.lua` if you want lint+format on Python:

```lua
-- in conform formatters_by_ft:
python = { 'ruff' },
-- in lint.linters_by_ft:
python = { 'ruff' },
```

## 4. Treesitter reality (the one real compromise)

Parsers are compiled `.so`/`.dll` files; with no C compiler you can't build
them, and binaries can't come in. Neovim ships a few **compiled into the
binary**, which work with zero setup:

`lua`, `vim`, `vimdoc`, `query`, `c`, `markdown`, `markdown_inline`
(and `regex` on 0.11+).

Everything else you'd normally install (bash, python, javascript, typescript,
tsx, json, yaml, html, toml, …) has **no parser** here. Effects:

- Those files fall back to Neovim's regex syntax highlighting (usable, less rich).
- TS folding / textobjects (`[f` / `]f`) no-op for them. Your `foldexpr()`
  already returns `'0'` when no parser exists, so it degrades cleanly.
- `render-markdown` keeps working — markdown parser is builtin.

**Advanced (only with a staging machine that has internet + a compiler):**
build/download the parser binaries there, base64-encode them (base64 is *text*,
so it passes your binary filter), transfer, decode on the box into
`%LOCALAPPDATA%\nvim-data\site\parser\<lang>.so`. Only worth it if you really
need TS for e.g. Python/TS on this host.

## 5. What this branch already changed (for reference)

- **`init.lua`** — removed the `vim.pack.add {…}` block and `PackChanged`
  build-hook autocmd; guarded `packadd nvim.difftool` with `pcall`.
- **`plugin/00-colorscheme.lua`** (new) — tokyonight setup + colorscheme moved
  here (with native packs, plugin `lua/` only joins rtp *after* `init.lua`).
- **`plugin/lsp.lua`** — `blink` → `fuzzy.implementation = 'lua'`; Mason calls
  wrapped in `pcall`; explicit `vim.lsp.enable { 'ts_ls','svelte','tailwindcss',
  'cssls','jsonls','eslint','bashls','html','ruff' }` (registry-independent).
- **`lua/luke/telescope.lua`** — dropped the `fzf` extension (no `.so` to load).
- **`plugin/treesitter.lua`** — `ensure_installed = {}` (nothing to compile).

## 6. Verify

```vim
:checkhealth
:lua print(vim.inspect(vim.lsp.get_clients()))     " TS / ruff attached?
:messages
```

Open a `.ts` and a `.py`: `gd` should jump to definitions and format-on-save
should run (prettier / ruff). `:Telescope` works; completion pops via Lua fuzzy.

---

## Linux / macOS (brief)

Same steps; the fetcher's default destination follows the OS
(`~/.local/share/nvim/site/pack/manual` on Linux,
`~/Library/Application Support/nvim/site/pack/manual` on macOS), and config
goes in `~/.config/nvim/`. Use `python3` instead of `python`.
