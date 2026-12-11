local messages = require("devtools.messages")
local inspect = require("devtools.inspect")

-- *** treesitter <leader>ts prefix, do I like this?
require("non-plugins.syntax_inspector").setup()
vim.cmd("nnoremap <leader>tsi :Inspect<CR>")
vim.cmd("nnoremap <leader>tsii :Inspect!<CR>") -- vim.inspect_pos() -- detailed
-- compact summary of the color influences at the cursor (extmark/treesitter groups)
vim.cmd("nnoremap <leader>tsic :InspectCompact<CR>")
vim.keymap.set('n', '<leader>tst', ":InspectTree<CR>")

vim.keymap.set('n', '<leader>tsd', function()
    local messages = require("devtools.messages")
    local node = vim.treesitter.get_node()
    -- TODO add color to output
    local info = format_dump(node)
    messages.ensure_open()
    messages.append(info)
end)

local query = vim.treesitter.query

vim.keymap.set('n', '<leader>tsc', function()
    local current_node = vim.treesitter.get_node():root()
    messages.open_append(inspect(current_node))

    -- local bufnr = vim.api.nvim_get_current_buf()
    -- for id, node, metadata, match in query:iter_captures(current_node, bufnr, first, last) do
    --     local name = query.captures[id] -- name of the capture in the query
    --     -- typically useful info about the node:
    --     local type = node:type() -- type of the captured node
    --     local row1, col1, row2, col2 = node:range() -- range of the capture
    --     -- ... use the info here ...
    -- end
end)




-- *** comment annotation colors (TODO, ***, PRN, !, ?, %%)
-- Colors live in palette.yaml under the comment_* roles and are applied by the
-- palette machinery, so a theme change recolors annotations along with code.
-- See wes_syntax_colors.lua (comment_annotations) for the capture => role map.
local wes = require("non-plugins.wes_syntax_colors")
wes.apply_comment_annotations(wes.load_palette())
