local M = {}
local api = vim.api
local source = debug.getinfo(1, "S").source:sub(2)

function M.load_palette()
    local root = vim.env.WES_DOTFILES
    if not root or root == "" then
        root = vim.fs.dirname(vim.uv.fs_realpath(source) or source) .. "/../../../.."
    end
    local python = vim.fs.joinpath(root, ".venv/bin/python")
    local palette = vim.fs.joinpath(root, "tools/wes_package/wes/syntax/palette.yaml")
    if vim.fn.executable(python) == 0 then
        error("The wes colorscheme needs the dotfiles Python environment at " .. python, 0)
    end

    local result = vim.system({
        python, "-c", [[
import json
import sys
from wes.syntax import load_palette

print(json.dumps(load_palette(sys.argv[1])))
]],
        palette,
    }, { cwd = root, text = true }):wait()
    if result.code ~= 0 then
        error("Could not load the wes.syntax palette:\n" .. vim.trim(result.stderr), 0)
    end
    return vim.json.decode(result.stdout)
end

local common = {
    text = {
        "variable", "variable.parameter", "variable.parameter.builtin", "variable.member", "variable.builtin",
        "constant", "module", "property", "label",
    },
    comment = { "comment", "comment.documentation", "string.documentation" },
    keyword = {
        "keyword", "keyword.conditional", "keyword.coroutine", "keyword.exception", "keyword.function",
        "keyword.import", "keyword.operator", "keyword.repeat", "keyword.return", "keyword.type", "boolean",
    },
    ["function"] = { "function", "function.method" },
    function_call = { "function.call", "function.method.call" },
    string = { "string", "string.regexp" },
    number = { "number", "number.float" },
    builtin = { "constant.builtin", "function.builtin", "module.builtin" },
    decorator = { "attribute", "attribute.builtin", "keyword.directive" },
    operator = { "operator" },
    punctuation = { "punctuation.bracket", "punctuation.delimiter" },
    escape = { "string.escape" },
    error = { "error" },
}

-- Include the extra captures OneDark Pro adds to the installed queries.
local overrides = {
    lua = {
        text = { "odp.class" },
        builtin = { "odp.plenary_function" },
        punctuation = { "constructor" },
    },
    python = {
        text = { "odp.import_module", "odp.interpolation", "odp.keyword", "odp.variable.parameter" },
        ["function"] = { "odp.base_constructor" },
        type = { "type", "type.definition", "type.builtin", "constructor" },
        builtin = { "odp.constructor", "odp.function.builtin" },
        decorator = { "odp.decorator", "odp.decorator.function" },
        keyword = { "odp.keyword.class" },
        operator = { "odp.operator.splat" },
        punctuation = {
            "odp.punctuation.bracket", "odp.punctuation.special",
            "odp.bracket.subscript.open", "odp.bracket.subscript.close",
        },
        escape = { "punctuation.special", "function.macro" },
    },
}

function M.apply(colors)
    for language, language_overrides in pairs(overrides) do
        for _, mapping in ipairs({ common, language_overrides }) do
            for role, captures in pairs(mapping) do
                for _, capture in ipairs(captures) do
                    local color = colors[role]
                    if role == "function_call" then
                        color = color or colors["function"]
                    end
                    api.nvim_set_hl(0, "@" .. capture .. "." .. language, { fg = color })
                end
            end
        end
    end
    -- OneDark uses this capture for both function definitions and calls on the
    -- right side of assignments. The base Lua query already distinguishes them.
    api.nvim_set_hl(0, "@odp.function_assignment.lua", {})
end

function M.setup()
    local function apply_palette()
        local ok, colors = pcall(M.load_palette)
        if ok then
            M.apply(colors)
        else
            vim.notify(colors, vim.log.levels.WARN)
        end
    end

    api.nvim_create_autocmd("ColorScheme", {
        group = api.nvim_create_augroup("WesSyntaxColors", { clear = true }),
        pattern = "onedark",
        callback = apply_palette,
    })
    apply_palette()
end

return M
