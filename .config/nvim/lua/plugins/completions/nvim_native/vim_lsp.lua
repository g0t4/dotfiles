-- TODO! outstanding issues:
--     see :checkhealth vim.lsp
--     TODO are warnings all gone now?
--
--   TODO why does xonsh ahve root dir ~
--     is this b/c of symlinked ~/.config/nvim?
--     this has to be a problem for loading way too many files
--     otherwise it should see `.git` dir
--     see :checkhealth vim.lsp
--          - xonsh (id: 3)
--          - Version: 0.2.1
--          - Root directory: ~
--          - Command: { "xonsh-lsp", "--stdio" }
--          - Settings: {}
--          - Attached buffers: 11, 8, 6


--
--
-- Native LSP for source buffers. Command-line completion stays in cmdline_cmp.lua.
require('plugins.completions.nvim_native.trace').setup()
require('plugins.completions.nvim_native.keymaps').setup({ auto_select = true })
vim.opt.completeopt = { "menuone", "noselect", "popup", "fuzzy", }
vim.diagnostic.config({
    signs = true, -- gutter signs
    virtual_text = false,
    underline = { severity = { min = vim.diagnostic.severity.INFO } },
    severity_sort = true,
    -- float = true -- TODO how to get hover help
})
-- TODO disable the following?
-- vim.lsp.inlay_hint.enable(false)
-- vim.lsp.codelens.enable(false)
-- vim.lsp.document_color.enable(false) -- FYI this apparently is not related to semantic_tokens? but smth for identifying literal color values?

-- FYI `:checkhealth vim.lsp` shows language servers and active features per buffer!

-- disable semantic_tokens to avoid adding highlights on top of treesitter highlighting...
--  maybe I can bring this back if it is useful for language server to provide this too...
--  but, the default comment style clashed with my colorful comment styles (i.e. find comment with "FYI") :hi @lsp.type.comment
--  I could just clear the highlight group... but, let's just nuke this for now...
--  TODO any utility in semantic_tokens beyond highlighting? kinda confusing that lsp-semantic-highlights is a separate help section
--    which suggests there are other uses for `:h lsp-semantic-tokens` beyond coloring code?
--    and yet there's no vim.lsp.semantic_highlights.enable(false)
--    so they seem intertwined?
vim.lsp.semantic_tokens.enable(false) -- FYI can also set this per LS IIRC
-- vim.lsp.log.set_level("trace")
vim.lsp.config("clangd", {
    cmd = { "clangd" },
    filetypes = { "c", "cpp", "cuda" },
    root_markers = { "compile_commands.json", "compile_flags.txt", ".clangd", ".git" },
    get_language_id = function(_, filetype)
        return filetype == "cuda" and "cuda-cpp" or filetype
    end,
})

vim.lsp.config("lua", {
    cmd = { "lua-language-server" },
    filetypes = { "lua" },
    root_markers = { ".luarc.json", ".luarc.jsonc", ".git" },
    workspace_required = false,
    diagnostics={
        libraryFiles = "Disable", -- default "Opened" https://luals.github.io/wiki/settings/#diagnosticslibraryfiles
    },
    settings = {
        Lua = {
            runtime = { version = "LuaJIT", path = { "?.lua", "?/init.lua" } },
            workspace = { checkThirdParty = false },
            completion = { callSnippet = "Both", keywordSnippet = "Replace" },
            -- Project globals belong in that project's .luarc.json.
            -- telemetry = { enable = true }, -- does this give me more logging? if so, where? (vim.lsp.log.get_filename())
            -- FYI try this per workspace
            --    lua-language-server --check E:\programming\myLuaProject --checklevel=Warning
        },
    },
})

vim.lsp.config("basedpyright", {
    cmd = { "basedpyright-langserver", "--stdio" },
    filetypes = { "python" },
    root_markers = { "pyrightconfig.json", "pyproject.toml", "setup.py", ".git" },
    workspace_required = false,
    settings = {
        basedpyright = {
            analysis = {
                -- Keep Pyright's checking level; Basedpyright defaults to stricter checks.
                typeCheckingMode = "standard",
                inlayHints = {
                    variableTypes = false, callArgumentNames = false,
                    functionReturnTypes = false, genericTypes = false,
                }
            }
        },
    },
})

vim.filetype.add({
    extension = { xsh = 'xonsh', xonshrc = 'xonsh' },
    filename  = { ['.xonshrc'] = 'xonsh', ['xonshrc'] = 'xonsh' },
})

vim.lsp.config("xonsh", {
    -- cmd = { "uv", "tool", "run", "-n", "xonsh-lsp" }, -- also works to explicitly use uv
    cmd = { "xonsh-lsp", "--stdio" },
    filetypes = { "xonsh" },
    root_markers = { { ".xonshrc", "xonshrc", ".git" } }, -- DOUBLE {{ }} is intentional ... do NOT remove that else each option is scanned one at a time and that means ~/.xonshrc will win every time unless you have a .xonshrc in the workspace root... IOTW ~/.xonshrc prevents ever using `.git` to mark workspace root if you havea  {} and not {{}}  b/c extra {} means equal precedence... first level down means in order exhaust the search (walk parents for each top level one by one)
    workspace_required = false,
    init_options = { pythonBackend = "pyright" },
    -- Neovim 0.12.5 sends didSave to unrelated clients in the same sync group.
    -- Recheck tests/nvim/lsp_save_isolation/repro.lua after upgrading Neovim.
    flags = { allow_incremental_sync = false },
    -- xonsh-lsp is pygls-based; by default pygls picks the first encoding Neovim
    -- advertises (utf-8). Given my other vim.lsp clients all use utf-16 then
    -- xonsh ends up in its own change-tracking group.
    -- Advertising only utf-16 makes pygls negotiate utf-16 so xonsh shares a
    -- sync group with lua/pyright etc. (no fork of xonsh-lsp needed).
    --
    -- use `:checkhealth vim.lsp` => search for position encoding (near end usually)
    -- where neovim will warn if a client isn't utf-16
    capabilities = {
        general = {
            positionEncodings = { "utf-16" },
        },
    },
})

vim.lsp.config("typescript", {
    -- npm install -g typescript-language-server
    -- TODO do I also need to install typescript (and @X version?)
    cmd = { "typescript-language-server", "--stdio" },
    filetypes = { "javascript", "javascriptreact", "typescript", "typescriptreact" },
    root_markers = { "tsconfig.json", "jsconfig.json", "package.json", ".git" },
    workspace_required = false,
    settings = {
        typescript = { format = { insertSpaceAfterOpeningAndBeforeClosingNonemptyBraces = true } },
    },
})

vim.lsp.config("docker", {
    -- ?? any issues after switching to new go based LS?
    --   https://github.com/docker/docker-language-server
    --   go install github.com/docker/docker-language-server/cmd/docker-language-server@latest
    --   supports Dockerfile, compose, bake files ... IIRC old one is Dockerfile only?
    --
    cmd = { "docker-language-server", "start", "--stdio" },
    filetypes = { "dockerfile" },
    -- TODO what root markers? Dockerfile might be fine for a root dir? diff Dockerfiles then have diff workspaces?
    root_markers = { "Dockerfile", "compose.yaml", "docker-compose.yml", ".git" },
    workspace_required = false,

    -- * prior docker LS:
    --   https://www.npmjs.com/package/dockerfile-language-server-nodejs
    --
    --   FYI new server has support to run alongside dockerfile LS
    --   - use this to remove duplicate diagnostics: removeOverlappingIssues
    --
    -- prior LS (I used this via coc-docker)
    -- cmd = { "docker-langserver", "--stdio" }, --

})

vim.lsp.config("yaml", {
    -- https://github.com/redhat-developer/yaml-language-server
    -- npm install -g yaml-language-server
    cmd = { "yaml-language-server", "--stdio" },
    filetypes = { "yaml" }, -- Ansible buffers have their own filetype/server.
    root_markers = { ".yamllint", "package.json", ".git" },
    workspace_required = false,
    settings = {
        yaml = {
            format = { enable = false },
            schemaStore = { enable = true },
            schemas = {
                kubernetes = {
                    "k8s/*.yaml", "k8s/*.yml", "k8s/**/*.yaml", "k8s/**/*.yml",
                    "kubernetes/*.yaml", "kubernetes/*.yml",
                    "kubernetes/**/*.yaml", "kubernetes/**/*.yml",
                }
            },
        },
    },
})

vim.lsp.config("json", {
    -- npm install -g vscode-langservers-extracted
    cmd = { "vscode-json-language-server", "--stdio" },
    filetypes = { "json", "jsonc" },
    root_markers = { "package.json", ".git" },
    workspace_required = false,
    settings = {
        json = {
            validate = { enable = false },
            format = { keepLines = true },
            schemas = { {
                fileMatch = { ".luarc.json", ".luarc.jsonc" },
                url = "https://raw.githubusercontent.com/LuaLS/vscode-lua/master/setting/schema.json",
            } },
        },
    },
})

vim.lsp.config("css", {
    -- npm install -g vscode-langservers-extracted
    cmd = { "vscode-css-language-server", "--stdio" },
    filetypes = { "css", "scss", "less" },
    root_markers = { ".git" },
    workspace_required = false,
    settings = {
        css = {
            validate = { enable = true },
        },
        scss = {
            validate = { enable = true },
        },
        less = {
            validate = { enable = true },
        },
    },
})

vim.lsp.config("html", {
    -- npm install -g vscode-langservers-extracted
    cmd = { "vscode-html-language-server", "--stdio" },
    filetypes = { "html" },
    root_markers = { ".git" },
    workspace_required = false,
    settings = {
        html = {
            validate = { enable = true },
        },
    },
})

vim.lsp.config("markdown", {
    -- npm install -g vscode-langservers-extracted
    cmd = { "vscode-markdown-language-server", "--stdio" },
    filetypes = { "markdown" },
    root_markers = { ".git" },
    workspace_required = false,
})

vim.lsp.config("eslint", {
    -- npm install -g vscode-langservers-extracted
    cmd = { "vscode-eslint-language-server", "--stdio" },
    filetypes = { "javascript", "javascriptreact", "typescript", "typescriptreact" },
    root_markers = { ".eslintrc", ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json", "eslint.config.js", "package.json", ".git" },
    workspace_required = false,
    settings = {
        eslint = {
            validate = true,
            packageManager = "npm",
            format = { enable = true },
        },
    },
})

vim.lsp.config("bash", {
    -- npm install -g bash-language-server
    cmd = { "bash-language-server", "start" },
    filetypes = { "sh" },
    root_markers = { ".shellcheckrc", ".git" },
    workspace_required = false,
})

vim.lsp.config("ansible", {
    cmd = { "ansible-language-server", "--stdio" },
    filetypes = { "ansible" },
    root_markers = { "ansible.cfg", ".git" },
    workspace_required = false,
    settings = {
        ansible = {
            validation = { enabled = true, lint = { enabled = true } },
            python = { interpreterPath = "python3" },
        },
    },
})

vim.lsp.config("nix", {
    cmd = { "nixd" },
    filetypes = { "nix" },
    root_markers = { "flake.nix", ".git" },
    workspace_required = false,
    settings = { nixd = { formatting = { command = { "nixfmt" } } } },
})

vim.lsp.config("treesitter_query", {
    cmd = { "ts_query_ls" },
    filetypes = { "query" },
    root_markers = { ".tsqueryrc.json", ".git" },
    workspace_required = false,
})

vim.lsp.config("fish", {
    cmd = { "fish-lsp", "start" },
    filetypes = { "fish" },
    root_markers = { "config.fish", ".git" },
    workspace_required = false,
    cmd_env = { fish_lsp_diagnostic_disable_error_codes = "2003 2001" },
    init_options = {
        workspaces = {
            paths = {
                defaults = {
                    vim.fn.expand("~/.config/fish"), "/opt/homebrew/share/fish",
                }
            }
        }
    },
})

local function format_buffer(range)
    if vim.bo.filetype == "yaml" or vim.bo.filetype == "ansible" then
        vim.cmd("normal! gg=G")
    elseif vim.bo.filetype == "xonsh" or vim.bo.filetype == "python" then
        -- Neither xonsh-lsp nor Pyright formats; keep the existing CLI formatters.
        local lines = vim.api.nvim_buf_get_lines(0, 0, -1, false)
        local yapf = vim.fn.exepath("yapf")
        if yapf == "" then
            yapf = vim.fn.expand("~/repos/github/g0t4/dotfiles/.venv/bin/yapf")
        end
        local cmd = vim.bo.filetype == "xonsh" and { "xonsh", "format", "-" } or {
            yapf, "--style",
            "{column_limit: 400, allow_split_before_dict_value: False, join_multiple_lines: False}",
        }
        if range and vim.bo.filetype == "python" then
            vim.list_extend(cmd, { "--lines", string.format("%d-%d", range[1], range[2]) })
        end
        local output = vim.fn.systemlist(cmd, table.concat(lines, "\n") .. "\n")
        if vim.v.shell_error ~= 0 then
            vim.notify(cmd[1] .. " format failed:\n" .. table.concat(output, "\n"), vim.log.levels.ERROR)
            return
        end
        vim.api.nvim_buf_set_lines(0, 0, -1, false, output)
    else
        vim.lsp.buf.format({ async = true })
    end
end

vim.api.nvim_create_user_command("FormatBuffer", function() format_buffer() end, {})

-- FYI wes checklist when reviewing new config
-- 1. goto jumping works (gd/F12, <leader>gr/F24 for references opens loclist)
-- 2. hover help (shift+K)
-- 3. rename local variable (F2/<leader>rn)
-- 4. diagnostics jumping ]g and [g
-- 5. completions (as I type + on-demand)
-- 6. formatting file/selection (when applicable for language/server)

vim.api.nvim_create_autocmd("LspAttach", {
    group = vim.api.nvim_create_augroup("native_lsp_mappings", { clear = true }),
    callback = function(args)
        local client = vim.lsp.get_client_by_id(args.data.client_id)
        if not client then return end
        if client:supports_method("textDocument/completion") then
            -- 'autocomplete' collects the LSP omnifunc and LuaSnip source in
            -- the same popup. Keep native LSP acceptance and manual requests.
            vim.lsp.completion.enable(true, client.id, args.buf)
            vim.bo[args.buf].omnifunc = "v:lua.require'plugins.completions.nvim_native.sources'.omnifunc"
        end

        local function map(mode, lhs, rhs, desc)
            vim.keymap.set(mode, lhs, rhs, { buffer = args.buf, silent = true, desc = desc })
        end
        map("n", "gd", vim.lsp.buf.definition, "LSP definition")
        map("n", "<F12>", vim.lsp.buf.definition, "LSP definition")
        map("n", "gt", vim.lsp.buf.type_definition, "LSP type definition")
        map("n", "gy", vim.lsp.buf.type_definition, "LSP type definition")
        map("n", "<leader>gi", vim.lsp.buf.implementation, "LSP implementation")
        map("n", "<leader>ge", vim.lsp.buf.declaration, "LSP declaration")
        map("n", "<leader>gr", vim.lsp.buf.references, "LSP references")
        map("n", "<F24>", vim.lsp.buf.references, "LSP references")
        map("n", "<leader>gru", function()
            vim.lsp.buf.references({ includeDeclaration = false })
        end, "LSP usages")
        map("n", "K", vim.lsp.buf.hover, "LSP hover")
        map("n", "<leader>rn", vim.lsp.buf.rename, "LSP rename")
        map("n", "<F2>", vim.lsp.buf.rename, "LSP rename")
        map("n", "<leader>co", vim.lsp.buf.document_symbol, "LSP document symbols")
        map("n", "<leader>cs", vim.lsp.buf.workspace_symbol, "LSP workspace symbols")
        --
        -- * result movement
        map("n", "<leader>cf", ":cfirst<CR>", "First result")
        map("n", "<leader>cn", ":cnext<CR>", "Next result")
        map("n", "<leader>cp", ":cprevious<CR>", "Previous result")
        map("n", "<leader>cl", ":clast<CR>", "Last result")
        --
        -- * file movement
        map("n", "<leader>cnf", ":cnfile<CR>", "Next file")
        map("n", "<leader>cNf", ":cNfile<CR>", "Previous file")
        map("n", "<leader>cpf", ":cpfile<CR>", "Previous file")
        --

        map("n", "<leader>cd", function()
            local diagnostics = vim.diagnostic.get(0)
            if #diagnostics > 0 then
                vim.diagnostic.setloclist({ open = true })
                return
            end

            -- * if no diagnostics, attempt to show if it is b/c one or more language-servers are still busy loading
            --  FYI this is not intended to be definitive... just a hint to help
            local log = require("devtools.logs.logger"):universal()
            local message = "No diagnostics"
            local message_doing_something = ""
            for _, c in ipairs(vim.lsp.get_clients({ bufnr = 0 })) do
                -- local last_progress
                -- log:info("client.progress (ring buffer)", c.progress)
                local pending = c.progress.pending -- empty might mean not loading :) ... seems like yes... but, doing something does not mean still loading workspace, but if not pending then should mean loaded workspace
                -- FYI lua ls =>  pending = { [1333] = "Diagnosing workspace" },
                --   TODO I could look at "diagnosing workspace" or w/e statuses might be here?
                local doing_something = next(pending) ~= nil
                -- for progress in c.progress do
                --     --     -- log:warn("prog", progress)
                --     last_progress = progress.value
                -- end

                local status = {
                    name = c.name,
                    id = c.id,
                    doing_something = doing_something,
                    initialized = c.initialized,
                    stopped = c:is_stopped(),
                    -- requests = c.requests,
                    -- last_progress = last_progress,
                }
                -- log:info("stat", status)
                if doing_something then
                    message_doing_something = message_doing_something .. "\n" .. c.name
                end
            end
            vim.lsp.status() --  is terrible (dumps progress message ring buffer per LSP client, useless)
            if message_doing_something ~= "" then
                message = message .. "\n\nLSP servers doing_something:" .. message_doing_something
            end
            vim.notify(message, vim.log.levels.INFO)
        end, "Buffer diagnostics")

        local function on_jump(diagnostic, bufnr)
            if not diagnostic then return end

            vim.diagnostic.show(
                diagnostic.namespace,
                bufnr,
                { diagnostic },
                -- show as virtual text instead of hover window:
                { virtual_lines = { current_line = true }, virtual_text = false }
            )
        end
        map("n", "gl", vim.diagnostic.open_float)
        map("n", "[g", function() vim.diagnostic.jump({ count = -1, on_jump = on_jump}) end, "Previous diagnostic")
        map("n", "]g", function() vim.diagnostic.jump({ count = 1, on_jump = on_jump}) end, "Next diagnostic")
        map("n", "[e", function()
            vim.diagnostic.jump({ count = -1, severity = vim.diagnostic.severity.ERROR })
        end, "Previous error")
        map("n", "]e", function()
            vim.diagnostic.jump({ count = 1, severity = vim.diagnostic.severity.ERROR })
        end, "Next error")
        map("n", "<leader>ca", vim.lsp.buf.code_action, "LSP code actions")
        map("x", "<leader>ca", vim.lsp.buf.code_action, "LSP code actions for selection")
        map("n", "<leader>cal", function()
            local row = vim.api.nvim_win_get_cursor(0)[1]
            vim.lsp.buf.code_action({
                range = {
                    start = { row, 0 }, ["end"] = { row, #vim.api.nvim_get_current_line() },
                }
            })
        end, "LSP line actions")
        map("n", "<leader>cqf", function()
            vim.lsp.buf.code_action({ context = { only = { "quickfix" } }, apply = true })
        end, "LSP quick fix")
        map("n", "<leader>cas", function()
            vim.lsp.buf.code_action({ context = { only = { "source" } } })
        end, "LSP source actions")
        map({ "n", "x" }, "<leader>car", function()
            vim.lsp.buf.code_action({ context = { only = { "refactor" } } })
        end, "LSP refactor actions")
        map("n", "<leader>f", format_buffer, "Format buffer")
        map("n", "<S-M-f>", format_buffer, "Format buffer")
        local function format_selection()
            if vim.bo.filetype == "python" then
                format_buffer({ vim.fn.line("'<"), vim.fn.line("'>") })
            else
                vim.lsp.buf.format({ async = true })
            end
        end
        map("x", "<leader>f", format_selection, "Format selection")
        map("x", "<S-M-f>", format_selection, "Format selection")
        map("i", "<S-M-f>", "<C-o>:FormatBuffer<CR>", "Format buffer")
        map("i", "<C-Space>", vim.lsp.completion.get, "LSP completion")

    end,
})

vim.lsp.enable({
    "clangd",
    "lua",
    "basedpyright",
    "xonsh",
    "typescript",
    "docker",
    "yaml",
    "json",
    "css",
    "html",
    "markdown",
    -- "eslint", -- some damn error about path not set crap, fuck it then
    "bash",
    "ansible",
    "nix",
    "treesitter_query",
    "fish",
})

vim.keymap.set({ "n" }, "<leader>chl", function() vim.cmd('checkhealth vim.lsp') end, { desc = "Check LSP health" })
-- TODO? :lua vim.cmd('tabnew ' .. vim.lsp.log.get_filename())
