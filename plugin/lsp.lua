-- Completion: blink.cmp + LuaSnip
-- (Must be set up before LSP so get_lsp_capabilities() works)
require 'luke.snippets'

require('blink.cmp').setup {
  keymap = {
    preset = 'default',
  },

  cmdline = {
    completion = { menu = { auto_show = true } },
  },

  appearance = {
    nerd_font_variant = 'mono',
  },

  snippets = {
    preset = 'luasnip',
  },

  sources = {
    default = { 'lsp', 'path', 'snippets', 'buffer' },
  },
  fuzzy = { implementation = 'lua' },
}

-- LSP: no mason here (it can't install anything in restricted envs). Servers
-- come from pip/npm and are enabled explicitly below — see OFFLINE_SETUP.md.

vim.api.nvim_create_autocmd('LspAttach', {
  group = vim.api.nvim_create_augroup('lsp_attach', { clear = true }),
  callback = function(args)
    local client = vim.lsp.get_client_by_id(args.data.client_id)
    if client == nil then
      return
    end

    if client.name == 'ruff' then
      client.server_capabilities.hoverProvider = false
    end

    local builtin = require 'telescope.builtin'

    vim.opt_local.omnifunc = 'v:lua.vim.lsp.omnifunc'
    vim.keymap.set('n', 'gd', builtin.lsp_definitions, { buffer = 0, desc = 'LSP: Go to definition' })
    vim.keymap.set('n', 'gr', builtin.lsp_references, { buffer = 0, desc = 'LSP: References' })
    vim.keymap.set('n', 'gD', vim.lsp.buf.declaration, { buffer = 0, desc = 'LSP: Go to declaration' })

    vim.keymap.set('n', '<leader>rn', vim.lsp.buf.rename, { buffer = 0, desc = 'LSP: Rename' })
    vim.keymap.set('n', '<leader>ca', vim.lsp.buf.code_action, { buffer = 0, desc = 'LSP: Code action' })
    vim.keymap.set('n', '<leader>wd', builtin.lsp_document_symbols, { buffer = 0, desc = 'LSP: Document symbols' })
    vim.keymap.set('n', '<leader>ww', function()
      builtin.diagnostics { root_dir = true }
    end, { buffer = 0, desc = 'LSP: Workspace diagnostics' })
  end,
})

vim.lsp.config('*', {
  capabilities = require('blink.cmp').get_lsp_capabilities(),
})

vim.lsp.config('jsonls', {
  settings = {
    json = {
      schemas = require('schemastore').json.schemas(),
      validate = { enable = true },
    },
  },
})

-- Start the servers you actually install via pip/npm (OFFLINE_SETUP.md).
-- nvim-lspconfig ships their default configs; binaries are found on $PATH.
-- ruff: lint + format + code actions. ty: types, go-to-definition, hover.
vim.lsp.enable { 'ruff', 'ty', 'jsonls', 'html', 'bashls' }
