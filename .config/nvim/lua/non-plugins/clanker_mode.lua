-- *** clanker_mode helpers

local default_options = { noremap = true, silent = true }

-- yp: copy this Neovim instance's PID to the clipboard
vim.keymap.set("n", "yp", function()
    local pid = tostring(vim.fn.getpid())
    vim.fn.setreg("+", pid)
    print("PID: " .. pid)
end, vim.tbl_extend("force", default_options, { desc = "Copy Neovim PID to clipboard" }))
