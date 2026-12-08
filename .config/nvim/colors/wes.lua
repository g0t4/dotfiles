local wes = require("non-plugins.wes_syntax_colors")
local colors = wes.load_palette()
local set_hl = vim.api.nvim_set_hl
local split_background = "#2d313b"

vim.o.background = "dark"
if vim.g.colors_name ~= "wes" then
    vim.cmd.highlight("clear")
end
vim.g.colors_name = "wes"

local groups = {
    Normal = { fg = colors.text, bg = colors.background },
    NormalNC = { fg = colors.text, bg = split_background },
    CursorLine = { bg = split_background },
    CursorLineNr = { fg = colors.keyword, bg = split_background },
    LineNr = { fg = colors.comment, bg = colors.background },
    WinSeparator = { fg = colors.comment, bg = colors.background },
    StatusLineNC = { fg = colors.comment, bg = "#282c34" },
    Visual = { bg = "#414858" },
    Folded = { fg = "#8b929e", bg = "#30333d" },
    DiffAdd = { fg = colors.diff_add },
    DiffDelete = { fg = colors.diff_delete },
    DiffChange = { bg = colors.diff_change_bg },
    DiffText = { bg = colors.diff_text_bg },
    diffAdded = { link = "DiffAdd" },
    diffRemoved = { link = "DiffDelete" },
    diffOldFile = { link = "DiffDelete" },
    diffNewFile = { link = "DiffAdd" },
    diffFile = { fg = colors.diff_header },
    diffIndexLine = { link = "diffFile" },
    diffLine = { fg = colors.diff_hunk },
    diffSubname = { link = "diffLine" },
    Comment = { fg = colors.comment },
    Constant = { fg = colors.number },
    String = { fg = colors.string },
    Identifier = { fg = colors.text },
    Function = { fg = colors.func },
    Statement = { fg = colors.keyword },
    Keyword = { fg = colors.keyword },
    Operator = { fg = colors.operator },
    PreProc = { fg = colors.decorator },
    Type = { fg = colors.type },
    Special = { fg = colors.escape },
    Error = { fg = colors.error },

    -- nvim-cmp completion menu (see ask-openai.nvim cmp_slash_commands.lua for
    -- which groups the AskAgentInput slash command menu actually uses):
    --   kind -> role mapping is semantic: skills are CompletionItemKind.Class
    --   (type's color, same role used for class names), other commands are
    --   CompletionItemKind.Function (function's color)
    CmpItemAbbr = { fg = colors.text },
    CmpItemAbbrMatch = { fg = colors.builtin }, -- matched prefix stands out (teal)
    CmpItemAbbrMatchFuzzy = { fg = colors.comment }, -- fuzzy matches recede
    CmpItemAbbrDeprecated = { fg = colors.comment },
    CmpItemMenu = { fg = colors.comment }, -- "skill" annotation stays quiet
    CmpItemKind = { fg = colors.comment },
    CmpItemKindClassIcon = { fg = colors.type }, -- skill icon
    CmpItemKindFunctionIcon = { fg = colors.func }, -- command icon
}

for group, attrs in pairs(groups) do
    set_hl(0, group, attrs)
end
wes.apply(colors)
wes.apply_comment_annotations(colors)
