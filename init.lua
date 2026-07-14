vim.g.mapleader = ' '
vim.g.maplocalleader = ' '

-- Plugins load natively from the "manual" pack dir — no plugin manager / git:
--   Windows: %LOCALAPPDATA%\nvim-data\site\pack\manual\start\<plugin>
--   Unix:    ~/.local/share/nvim/site/pack/manual/start/<plugin>
-- See OFFLINE_SETUP.md and fetch-plugins.py.

-- Optional built-in opt plugin; ignore quietly if absent on this host.
pcall(vim.cmd.packadd, 'nvim.difftool')
