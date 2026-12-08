local messages = require("devtools.messages")
local inspect = require("devtools.inspect")

-- *** treesitter <leader>ts prefix, do I like this?
require("non-plugins.syntax_inspector").setup()
vim.cmd("nnoremap <leader>tsi :Inspect<CR>")
vim.cmd("nnoremap <leader>tsii :Inspect!<CR>") -- vim.inspect_pos() -- detailed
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




-- *** comment annotation colors
-- Deliberately NOT taken from palette.yaml: these must out-shout code colors.
-- They are tuned to the palette instead: same dark background (#1f2229), same
-- mid-lightness / muted chroma (~S40 L70) as the syntax roles, so they read as
-- "loud but part of the scheme" rather than neon. Hue families are kept
-- separate so no annotation can be confused with a syntax role.

---@type table<string, string> -- suffix (without @comment_) => fg hex
local comment_annotation_colors = {
    todo = "#e5c07b", -- amber: warm, classic TODO, distinct from tan type/escape
    asterisks = "#d091c9", -- orchid: magenta-adjacent but softer, distinct from keyword purple
    prn = "#86d0a8", -- mint green: distinct from string's olive green (#acd095)
    single_bang = "#e0697e", -- rose red: alarm, distinct from error (#ee7e78)
    single_question = "#7cc4e0", -- sky blue: question, distinct from func blue (#82b0df)
}

-- foreground for "bang" (emphasized) variants: the palette background, so a
-- filled marker looks like a badge cut out of the editor rather than a sticker.
local badge_fg = "#1f2229"

---@param suffix string
---@param attrs vim.api.keyset.highlight
local function set_comment_hl(suffix, attrs)
    vim.api.nvim_set_hl(0, "@comment_" .. suffix, attrs)
end

for suffix, fg in pairs(comment_annotation_colors) do
    set_comment_hl(suffix, { fg = fg }) -- e.g. TODO / *** / PRN / ! / ?
end

-- "bang" markers get filled badges: same hue as the plain marker, inverted.
set_comment_hl("todo_bang", { bg = comment_annotation_colors.todo, fg = badge_fg, bold = true }) -- TODO!
set_comment_hl("asterisks_bang", { bg = comment_annotation_colors.asterisks, fg = badge_fg, bold = true }) -- ***!
set_comment_hl("prn_bang", { bg = comment_annotation_colors.prn, fg = badge_fg, bold = true }) -- PRN! / FYI!
set_comment_hl("triple_bang", { bg = comment_annotation_colors.single_bang, fg = badge_fg, bold = true }) -- !!!
set_comment_hl("triple_question", { bg = comment_annotation_colors.single_question, fg = badge_fg, bold = true }) -- ???

-- cell dividers (iron.nvim REPL notebooks) keep the default fg; the underline
-- alone is enough of a marker, and coloring them fights the annotations above.
set_comment_hl("cell_devider", { underline = true }) -- %%
set_comment_hl("cell_devider_bang", { bold = true, underline = true }) -- %%!
