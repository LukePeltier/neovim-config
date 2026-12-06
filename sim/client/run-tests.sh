#!/usr/bin/env bash
# Runs inside the client container. Follows OFFLINE_SETUP.md as literally as
# possible and reports PASS/FAIL/WARN per step. Exit code = number of FAILs.
set -uo pipefail

REPO=${CONFIG_REPO:-LukePeltier/neovim-config}
REF=${CONFIG_REF:-offline-windows}
RAW="https://raw.githubusercontent.com/$REPO/$REF"
OUT=/out
mkdir -p "$OUT"
LOG="$OUT/run.log"
: >"$LOG"

fails=0 warns=0
pass() { printf '  \e[32mPASS\e[0m %s\n' "$*" | tee -a "$LOG"; }
fail() { printf '  \e[31mFAIL\e[0m %s\n' "$*" | tee -a "$LOG"; fails=$((fails + 1)); }
warn() { printf '  \e[33mWARN\e[0m %s\n' "$*" | tee -a "$LOG"; warns=$((warns + 1)); }
section() { printf '\n== %s ==\n' "$*" | tee -a "$LOG"; }
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$@"; }

expect() { # expect <want> <label> <curl args...>
  local want=$1 label=$2; shift 2
  local got; got=$(code "$@")
  if [ "$got" = "$want" ]; then pass "$label ($got)"; else fail "$label: want $want, got $got"; fi
}

section "1. Network policy sanity"
expect 000 "no direct route (proxy bypassed)" --noproxy '*' https://example.com
expect 403 "other hosts blocked" https://example.com
expect 403 "git clone over https blocked" "https://github.com/$REPO.git/info/refs?service=git-upload-pack"
expect 200 "github.com browsable (HTML)" "https://github.com/$REPO"
expect 403 "release binary blocked" https://github.com/neovim/neovim/releases/download/v0.12.4/nvim-win64.zip
expect 200 "raw .lua allowed" "$RAW/init.lua"
expect 403 "raw .py refused by extension" "$RAW/fetch-plugins.py"
expect 200 "api.github.com allowed" "https://api.github.com/repos/$REPO"

section "2. Bootstrap (OFFLINE_SETUP.md §1)"
cd /root
if curl -fsSL --max-time 30 -o fetch-plugins.txt "$RAW/fetch-plugins.txt" 2>/dev/null; then
  pass "downloaded fetch-plugins.txt as documented"
elif [ "${SIM_LOCAL_CONFIG:-0}" = 1 ]; then
  warn "fetch-plugins.txt not on GitHub yet; using working-tree copy"
else
  fail "documented download of fetch-plugins.txt failed"
fi
[ "${SIM_LOCAL_CONFIG:-0}" = 1 ] && cp /src/fetch-plugins.txt .

if [ "${SIM_LOCAL_CONFIG:-0}" = 1 ]; then
  warn "SIM_LOCAL_CONFIG=1: using working-tree config + manifest instead of GitHub"
  mkdir -p ~/.config/nvim
  (cd /src && cp -r init.lua plugin lua snippets nvim-pack-lock.json ~/.config/nvim/ \
    && { [ -f .stylua.toml ] && cp .stylua.toml ~/.config/nvim/ || true; })
  cp /src/manifest.json .
  FETCH_CONFIG=0 python3 fetch-plugins.txt >"$OUT/fetch.log" 2>&1
else
  python3 fetch-plugins.txt >"$OUT/fetch.log" 2>&1
fi
rc=$?
tail -n 5 "$OUT/fetch.log" | sed 's/^/    /'
[ $rc = 0 ] && pass "fetch-plugins.txt exited 0" || fail "fetch-plugins.txt exited $rc (see out/fetch.log)"
errs=$(grep -c '^ *! ' "$OUT/fetch.log" || true)
[ "$errs" = 0 ] && pass "no per-file fetch errors" || warn "$errs per-file fetch errors (see out/fetch.log)"

PACK=~/.local/share/nvim/site/pack/manual/start
n=$(find "$PACK" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l)
[ "$n" -ge 40 ] && pass "$n plugins installed" || fail "only $n plugins installed"
[ -f ~/.config/nvim/init.lua ] && pass "config installed" || fail "config missing"

section "3. Tooling via npm / pip (OFFLINE_SETUP.md §2)"
npm_pkgs=(vscode-langservers-extracted bash-language-server @vscode/ripgrep)
for p in "${npm_pkgs[@]}"; do
  if npm install -g --no-fund --no-audit "$p" >>"$OUT/npm.log" 2>&1; then
    pass "npm $p@$(npm ls -g --depth=0 --json 2>/dev/null | python3 -c "import json,sys;print(json.load(sys.stdin)['dependencies']['$p']['version'])" 2>/dev/null)"
  else
    fail "npm $p (see out/npm.log)"
  fi
done
for p in ruff ty; do
  if pip install --quiet "$p" >>"$OUT/pip.log" 2>&1; then
    pass "pip $p==$("$p" --version | awk '{print $2}')"
  else
    fail "pip $p (see out/pip.log)"
  fi
done

# opt.lua only wires up @vscode/ripgrep on win32; do the Linux equivalent here.
rgbin=$(find "$(npm root -g)/@vscode" -path '*/bin/rg' -type f 2>/dev/null | head -1)
if [ -n "$rgbin" ]; then
  export PATH="$(dirname "$rgbin"):$PATH"
  pass "rg from @vscode/ripgrep: $(rg --version | head -1)"
else
  fail "no rg binary inside @vscode/ripgrep"
fi

section "4. Neovim $(nvim --version | head -1 | awk '{print $2}') startup"
nvim --headless -c 'lua vim.defer_fn(function()
  local out = {}
  local msgs = vim.api.nvim_exec2("messages", { output = true }).output
  table.insert(out, "MESSAGES:\n" .. msgs)
  local ok_ts = pcall(vim.treesitter.language.inspect, "lua")
  table.insert(out, "TS_LUA=" .. tostring(ok_ts))
  for _, m in ipairs({ "telescope", "blink.cmp", "oil", "leap", "harpoon", "conform", "lint",
                       "gitsigns", "lualine", "which-key", "snacks", "noice", "persistence" }) do
    table.insert(out, "MOD " .. m .. "=" .. tostring((pcall(require, m))))
  end
  for _, b in ipairs({ "git", "rg", "ruff", "ty", "vscode-json-language-server",
                       "vscode-html-language-server", "bash-language-server" }) do
    table.insert(out, "EXE " .. b .. "=" .. vim.fn.executable(b))
  end
  vim.fn.writefile(vim.split(table.concat(out, "\n"), "\n"), "/out/nvim-report.txt")
  vim.cmd("qa!")
end, 3000)' >"$OUT/nvim-stdout.log" 2>&1
rc=$?
[ $rc = 0 ] && pass "nvim exited 0" || fail "nvim exited $rc (see out/nvim-stdout.log)"
if [ -f "$OUT/nvim-report.txt" ]; then
  if grep -qiE 'E[0-9]+:|error|stack traceback' "$OUT/nvim-report.txt" "$OUT/nvim-stdout.log"; then
    fail "errors during startup (see out/nvim-report.txt, out/nvim-stdout.log)"
  else
    pass "no errors in :messages"
  fi
  while IFS= read -r line; do
    case $line in
      "MOD "*=true | "EXE "*=1 | TS_LUA=true) pass "${line}" ;;
      "MOD "* | "EXE "* | TS_LUA=*) fail "${line}" ;;
    esac
  done <"$OUT/nvim-report.txt"
else
  fail "nvim produced no report"
fi

section "5. Python editing (ruff + ty)"
proj=/root/pyproj
mkdir -p "$proj" && cd "$proj"
printf '[project]\nname = "demo"\nversion = "0"\n' >pyproject.toml
printf 'import sys\nimport os\n\n\ndef add(a: int, b: int) -> int:\n    return a+b\n\n\nx: str = add(1, 2)\n' >demo.py
nvim --headless demo.py -c 'lua vim.defer_fn(function()
  local out = {}
  for _, c in ipairs(vim.lsp.get_clients({ bufnr = 0 })) do table.insert(out, "LSP " .. c.name) end
  for _, d in ipairs(vim.diagnostic.get(0)) do table.insert(out, "DIAG " .. (d.source or "?") .. ": " .. d.message:gsub("\n", " ")) end
  vim.cmd("write")
  table.insert(out, "FORMATTED " .. table.concat(vim.api.nvim_buf_get_lines(0, 0, -1, false), "\\n"))
  vim.fn.writefile(out, "/out/python-report.txt")
  vim.cmd("qa!")
end, 8000)' >"$OUT/nvim-python.log" 2>&1
cd /root
if [ -f "$OUT/python-report.txt" ]; then
  grep -qx 'LSP ruff' "$OUT/python-report.txt" && pass "ruff attached to demo.py" || fail "ruff did not attach"
  grep -qx 'LSP ty' "$OUT/python-report.txt" && pass "ty attached to demo.py" || fail "ty did not attach"
  grep -q '^DIAG [Tt]y' "$OUT/python-report.txt" && pass "ty reports the int->str type error" || fail "no ty diagnostics (see out/python-report.txt)"
  grep -q '^DIAG [Rr]uff' "$OUT/python-report.txt" && pass "ruff reports lint (unused imports)" || fail "no ruff diagnostics (see out/python-report.txt)"
  grep -q 'return a + b' "$OUT/python-report.txt" && pass "format-on-save ran ruff" || fail "format-on-save did not reformat (see out/python-report.txt)"
else
  fail "python check produced no report (see out/nvim-python.log)"
fi

section "Summary"
echo "  fails=$fails warns=$warns  (logs in sim/out/)" | tee -a "$LOG"
[ -n "${HOST_UID:-}" ] && chown -R "${HOST_UID}:${HOST_GID:-$HOST_UID}" "$OUT" 2>/dev/null
exit "$fails"
