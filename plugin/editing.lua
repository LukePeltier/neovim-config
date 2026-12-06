-- Mini plugins
require('mini.ai').setup { n_lines = 500 }
require('mini.splitjoin').setup()
require('mini.align').setup()
require('mini.surround').setup {
  mappings = {
    add = 'gsa',
    delete = 'gsd',
    find = 'gsf',
    find_left = 'gsF',
    highlight = 'gsh',
    replace = 'gsr',
    update_n_lines = 'gsn',
  },
}
require('mini.bracketed').setup {
  undo = { suffix = '' },
}

-- Autopairs
require('nvim-autopairs').setup {
  ignored_next_char = '[%w%.]',
}

-- Conform (formatting)
require('conform').setup {
  notify_on_error = true,
  formatters_by_ft = {
    lua = { 'stylua' },
    python = { 'ruff_organize_imports', 'ruff_format' },
    sh = { 'shfmt' },
  },
  default_format_opts = {
    lsp_format = 'fallback',
  },
  format_on_save = function(bufnr)
    if vim.g.disable_autoformat or vim.b[bufnr].disable_autoformat then
      return
    end
    local bufname = vim.api.nvim_buf_get_name(bufnr)
    if bufname:match '/node_modules/' then
      return
    end
    return { timeout_ms = 500, lsp_format = 'fallback' }
  end,
}
vim.o.formatexpr = "v:lua.require'conform'.formatexpr()"

-- Lint
local lint = require 'lint'
lint.linters_by_ft = {
  -- python: ruff runs as an LSP server (see plugin/lsp.lua), no linter needed here
}
vim.api.nvim_create_autocmd({ 'BufWritePost', 'BufEnter' }, {
  group = vim.api.nvim_create_augroup('lint', { clear = true }),
  callback = function()
    lint.try_lint()
  end,
})

-- ts-comments
require('ts-comments').setup {}

