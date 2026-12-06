# Restricted-environment simulator

Reproduces the constraints in [../README.md](../README.md) with Docker so this
branch can be tested end to end without access to a real restricted machine.

```
sim/run.sh            # build + run the automated test suite (results in sim/out/)
sim/run.sh shell      # interactive shell in the restricted client
sim/run.sh logs       # follow the proxy's ALLOW / BLOCK / AGE log
sim/run.sh down       # tear everything down (incl. the proxy CA volume)
```

## How it works

- **`client`** (`client/Dockerfile`): Debian + Node 22 + Python 3 + git and the
  pinned Neovim (`NVIM_VERSION`, default `0.12.4`). No C/Rust/Go toolchains;
  the build fails if one sneaks in. Its network is `internal`, so the
  **only** way out is the proxy.
- **`proxy`** (`proxy/policy.py`, a mitmproxy addon), deny by default:
  - `raw.githubusercontent.com`, `api.github.com`: allowed, text only
  - `github.com`: HTML browsing only; git clone and non-HTML (release assets) blocked
  - script/binary extensions (`.py`, `.js`, `.exe`, `.zip`, …) refused by name;
    binary content refused regardless of name
  - npm / PyPI: allowed, but versions younger than `MIN_AGE_DAYS` (default 14)
    are hidden, the way a lagging package mirror behaves
  - everything else: 403

## Test suite (`client/run-tests.sh`)

1. Network policy sanity checks
2. Bootstrap exactly as `OFFLINE_SETUP.md` documents (`fetch-plugins.txt`)
3. pip / npm tooling install
4. Neovim startup: no errors, key modules load, tools on `PATH`
5. Python editing: ruff + ty attach, report diagnostics, format-on-save works

The exit code is the number of failures.

## Options

| Env var | Default | Effect |
|---|---|---|
| `SIM_LOCAL_CONFIG=1` | `0` | Test the working tree (config + `manifest.json` + fetch script) instead of what's on GitHub. Use before pushing. |
| `CONFIG_REF` | `offline-windows` | Branch / SHA to bootstrap from (GitHub mode). |
| `NVIM_VERSION` | `0.12.4` | Pinned Neovim in the client image. |
| `MIN_AGE_DAYS` | `14` | Package age floor for npm / PyPI. |
| `EXTRA_ALLOWED_HOSTS` | — | Comma-separated hosts to treat like raw GitHub. |

## Limits

- Linux client, not Windows: `%LOCALAPPDATA%` paths, `.cmd` shims and the
  win32 branch of `plugin/opt.lua` aren't exercised (the test puts
  `@vscode/ripgrep` on `PATH` itself).
- The extension/content rules approximate a real filter; a real one may
  differ in detail.
