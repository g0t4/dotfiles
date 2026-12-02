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
        "constant", "module", "property", "label", "markup", "markup.list.unchecked",
    },
    comment = { "comment", "comment.documentation", "string.documentation", "markup.link.url", "markup.quote" },
    keyword = {
        "keyword", "keyword.conditional", "keyword.coroutine", "keyword.exception", "keyword.function",
        "keyword.import", "keyword.operator", "keyword.repeat", "keyword.return", "keyword.type",
        "keyword.directive.define", "boolean", "markup.heading", "markup.heading.1", "markup.heading.2",
        "markup.heading.3", "markup.heading.4", "markup.heading.5", "markup.heading.6",
    },
    ["function"] = { "function", "function.method", "markup.link", "markup.link.label", "diff.delta" },
    function_call = { "function.call", "function.method.call" },
    type = { "type", "type.definition", "type.builtin", "constructor", "markup.strong", "tag" },
    string = { "string", "string.regexp", "string.special", "string.special.path", "string.special.url", "diff.plus" },
    number = { "number", "number.float" },
    builtin = {
        "constant.builtin", "function.builtin", "module.builtin",
        "markup.italic", "markup.list.checked", "markup.raw", "markup.raw.block",
    },
    decorator = { "attribute", "attribute.builtin", "constant.macro", "function.macro", "keyword.directive", "tag.attribute" },
    operator = { "operator" },
    punctuation = { "punctuation.bracket", "punctuation.delimiter", "markup.list", "tag.delimiter" },
    escape = { "string.escape", "string.special.symbol" },
    error = { "error", "diff.minus" },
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
    toml = {
        section_header = { "section_header" }
    }
}

function M.apply(colors, languages)
    if not languages then
        local installed = {}
        for _, path in ipairs(api.nvim_get_runtime_file("parser/*", true)) do
            local language = vim.fs.basename(path):match("^([%w_]+)%.")
            if language then
                installed[language] = true
            end
        end
        languages = vim.tbl_keys(installed)
    end
    for _, language in ipairs(languages) do
        local language_overrides = overrides[language] or {}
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
