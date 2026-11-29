local wes = require("non-plugins.wes_syntax_colors")
local colors = wes.load_palette()

require("onedarkpro").load({ theme = "onedark" })
vim.g.colors_name = "wes"
vim.api.nvim_set_hl(0, "Normal", { fg = colors.text, bg = colors.background })
wes.apply(colors)
