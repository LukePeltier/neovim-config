local file_ignore_patterns = {
  'bower_components',
  'static/plugins',
}

if _G.is_godot_project then
  vim.list_extend(file_ignore_patterns, {
    'addons/',
    '%.uid$',
    'server%.pipe$',
  })
end

require('telescope').setup {
  defaults = {
    file_ignore_patterns = file_ignore_patterns,
    prompt_prefix = '   ',
    selection_caret = ' ',
    entry_prefix = ' ',
    sorting_strategy = 'descending',
    layout_config = {
      horizontal = {
        prompt_position = 'bottom',
        preview_width = 0.55,
      },
      width = 0.87,
      height = 0.80,
    },
    mappings = {
      n = { ['q'] = require('telescope.actions').close },
    },
  },
  extensions = {
    fzf = {},
    ['ui-select'] = {
      require('telescope.themes').get_dropdown(),
    },
  },
}

-- Enable telescope extensions, if they are installed
pcall(require('telescope').load_extension, 'fzf')
pcall(require('telescope').load_extension, 'ui-select')
