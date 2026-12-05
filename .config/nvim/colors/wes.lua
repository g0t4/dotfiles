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
    DiffAdd = { fg = "#a6e3a1" },
    DiffDelete = { fg = "#f38ba8" },
    DiffChange = { bg = "#333231" },
    DiffText = { bg = "#2d474f" },
    diffAdded = { link = "DiffAdd" },
    diffRemoved = { link = "DiffDelete" },
    Comment = { fg = colors.comment },
    Constant = { fg = colors.number },
    String = { fg = colors.string },
    Identifier = { fg = colors.text },
    Function = { fg = colors["function"] },
    Statement = { fg = colors.keyword },
    Keyword = { fg = colors.keyword },
    Operator = { fg = colors.operator },
    PreProc = { fg = colors.decorator },
    Type = { fg = colors.type },
    Special = { fg = colors.escape },
    Error = { fg = colors.error },
}

for group, attrs in pairs(groups) do
    set_hl(0, group, attrs)
end
wes.apply(colors)
