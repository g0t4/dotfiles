function NvimTreeFindFileOrClose()
    if vim.bo.filetype == "NvimTree" then
        -- <C-l> should close tree view if its open and current window (that way I can <C-l> to quickly open and close it)
        vim.cmd("NvimTreeClose")
    else
        -- BUT, <C-l> always opens to current file if not in tree view, that way <C-l> doesn't toggle close/open when not in tree view
        vim.cmd("NvimTreeFindFile")
    end
end

function testUI()
    vim.ui.input({ prompt = "Rename File: " }, function(input)
        vim.notify(input)
    end)
end

return {

    -- TODO 2026-12-05 remove if I like rename in commandline now
    -- {
    --     enabled = false
    --     'stevearc/dressing.nvim',
    --     opts = {},
    --     -- https://github.com/stevearc/dressing.nvim#configuration
    --     -- FYI I liked:
    --     --   in nvim-tree r/a (rename/add) files are done right next to cursor position
    --     --      vs in commandline (but the little boxes are really narrow and... command line gives plenty of room to see full filename when renaming and I hate narrow dressing boxes (yes I can prolly expand but lets just see if I can habituate commandline)
    --     --   good deal, ESC twice in float window cancels/closes it
    --     --     also, in insert mode Ctrl=C closes
    -- },

    -- {
    --     "MunifTanjim/nui.nvim",
    --     config = function()
    --         local Input = require("nui.input")
    --         local Select = require("nui.menu")
    --         -- Override vim.ui.input
    --         vim.ui.input = function(opts, on_confirm)
    --             local input_popup = Input({
    --                 position = "50%",
    --                 size = { width = 40 },
    --                 border = {
    --                     style = "rounded",
    --                     text = { top = opts.prompt or "Input" },
    --                 },
    --             }, {
    --                 on_submit = function(value)
    --                     on_confirm(value)
    --                 end,
    --             })
    --             input_popup:mount()
    --         end
    --         -- Override vim.ui.select
    --         vim.ui.select = function(items, opts, on_choice)
    --             local menu_items = {}
    --             for _, item in ipairs(items) do
    --                 table.insert(menu_items, Select.item(item))
    --             end
    --             local select_popup = Select({
    --                 position = "50%",
    --                 size = { width = 40, height = 10 },
    --                 border = {
    --                     style = "rounded",
    --                     text = { top = opts.prompt or "Select an option" },
    --                 },
    --                 win_options = { winblend = 10 },
    --             }, {
    --                 lines = menu_items,
    --                 on_submit = function(item)
    --                     on_choice(item.text)
    --                 end,
    --             })
    --             select_popup:mount()
    --         end
    --     end,
    -- },

    {
        'nvim-tree/nvim-web-devicons',
        lazy = true, -- load only when require'd
    },

    {
        "nvim-tree/nvim-tree.lua",
        dependencies = {
            "nvim-tree/nvim-web-devicons",
        },
        keys = {
            { "<C-l>",   ":lua NvimTreeFindFileOrClose()<CR>", mode = "n", noremap = true, silent = true },
            { "<C-S-l>", ":NvimTreeFindFileToggle<CR>",        mode = "n", noremap = true, silent = true },
        },
        config = function()
            -- TODO! is this still an issue? I commented this out and it doesn't change cursorline:
            vim.cmd [[
                " without this, the cursor line in NvimTree is blindingly bright...
                " and for some reason once it is used it sets CursorLine in subsequently opened files...
                "   so add this in EARLY!
                highlight! link NvimTreeCursorLine CursorLine
            ]]

            require("nvim-tree").setup({
                view = {
                    -- ** none of this works to stop resizing on file open... UGH
                    --   := require("nvim-tree").config.view
                    -- width = 50 -- by default this is 30... setting this does determine width
                    -- width = {
                    --     -- min = 30 -- overriding this still triggers a resize to 30 every time.. not acting as a minimum
                    -- },
                    -- adaptive_size is for floating window only, AFAICT in code:
                    --    https://github.com/nvim-tree/nvim-tree.lua/blob/1c733e8c1957dc67f47580fe9c458a13b5612d5b/lua/nvim-tree/view.lua#L351C24-L352C54
                    -- also doesn't do what it suggests:
                    -- preserve window size ... allegedly when OPENING a file (else it reverts to auto size, defaulting to override any resizes I've done)
                    -- preserve_window_proportions = true,

                },
                notify = {
                    -- stop the INFO notices espeically (when create/delete a file and it works... it blocked my screen! yuck)
                    threshold = vim.log.levels.WARN,
                    -- :help nvim-tree-opts-notify
                    -- ALSO, :help nvim-notify.txt " shows levels
                },
                update_focused_file = {
                    enable = true, -- update the focused file on `BufEnter`, so when I switch files (i.e. w/ telescope) it shows the latest in the tree view to avoid confusing me (like vscode)
                    -- THAT SAID, maybe I really shouldn't rely on tree view to show file name, gotta habituate using statusline for that?
                    -- if setting this is a burden for perf then I should get rid of it, IIAC this has no impact if nvim-tree is closed?

                    -- FYI, I am very particular about the current root dir (think workspace/project)
                    -- update_root.enable -- I don't wanna update root dir if I open a file outside the current root dir, I also don't expect that to show in nvim-tree
                },
                renderer = {

                    -- show only folder name of root dir (not full path or even ~/ path):
                    root_folder_label = ":t", -- `:help filename-modifiers` for more choices, this is aka root_folder_modifier IIRC
                },
                filters = {
                    -- -- btw true/exclude == filtered out, false/include == shown
                    -- dotfiles = false, -- false = show dotfiles, false (default)
                    custom = { -- hidden:
                        "^\\.git",
                    },
                    -- exclude = { -- show: (don't filter out)
                    -- }
                },
                on_attach = function(bufnr)
                    local api = require("nvim-tree.api")
                    -- have to provide all defaults if overriding:
                    api.config.mappings.default_on_attach(bufnr)

                    -- defaults: https://github.com/nvim-tree/nvim-tree.lua/blob/c09ff35/lua/nvim-tree/keymap.lua#L47

                    vim.keymap.set('n', '<F2>', api.fs.rename, { buffer = bufnr })
                end,
            })
            -- PRN telescope integration => actions menu (https://github.com/nvim-tree/nvim-tree.lua/wiki/Recipes#creating-an-actions-menu-using-telescope)
            -- FYI `g?` shows help overlay with keymaps for actions
        end,
        init = function()
            -- must load early to disable netrw (else causes problems with nvim-tree)...
            --    FYI init runs before plugin is loaded, and seems to run soon enough that it works for ensuring netrw is disabled
            --    test of if this works is to do `nvim .` and see if it loads netrw or empty doc
            vim.g.loaded_netrw = 1
            vim.g.loaded_netrwPlugin = 1
        end,
    },

    -- {
    --     "nvim-neo-tree/neo-tree.nvim",
    --     branch = "v3.x",
    --     dependencies = {
    --         "nvim-lua/plenary.nvim",
    --         "nvim-tree/nvim-web-devicons", -- not strictly required, but recommended
    --         "MunifTanjim/nui.nvim",
    --         -- "3rd/image.nvim", -- Optional image support in preview window: See `# Preview Mode` for more information
    --     }
    -- },
}
