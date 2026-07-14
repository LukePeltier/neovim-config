-- Colorscheme lives here (not in init.lua) because with native packs, a
-- plugin's lua/ only joins the runtimepath AFTER init.lua has run.
require('tokyonight').setup { transparent = true }
vim.cmd.colorscheme 'tokyonight-night'
