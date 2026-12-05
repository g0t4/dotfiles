local M = {}
local api = vim.api
local source = debug.getinfo(1, "S").source:sub(2)

local function yaml_mapping(node)
    if node:type() == "block_mapping" or node:type() == "flow_mapping" then
        return node
    end
    for child in node:iter_children() do
        if child:named() and child:type() ~= "comment" then
            return yaml_mapping(child)
        end
    end
end

local function yaml_scalar(node, contents)
    local text = vim.treesitter.get_node_text(node, contents)
    local quote = text:sub(1, 1)
    if quote == "'" then
        return (text:sub(2, -2):gsub("''", "'"))
    end
    if quote == '"' then
        return text:sub(2, -2)
    end
    return text
end

local function yaml_entries(node, contents)
    local entries = {}
    for pair in yaml_mapping(node):iter_children() do
        local key = pair:field("key")[1]
        if key then
            entries[yaml_scalar(key, contents)] = pair:field("value")[1]
        end
    end
    return entries
end

function M.load_palette(theme)
    local root = vim.env.WES_DOTFILES
    if not root or root == "" then
        root = vim.fs.dirname(vim.uv.fs_realpath(source) or source) .. "/../../../.."
    end
    local palette = vim.fs.joinpath(root, "tools/wes_package/wes/syntax/palette.yaml")
    local contents = table.concat(vim.fn.readfile(palette), "\n")
    local parser = vim.treesitter.get_string_parser(contents, "yaml")
    local entries = yaml_entries(parser:parse()[1]:root(), contents)
    theme = theme or yaml_scalar(entries.default_theme, contents)
    local themes = yaml_entries(entries.themes, contents)

    local colors = {}
    local selected = assert(themes[theme], "Unknown Neovim palette theme: " .. theme)
    for role, value in pairs(yaml_entries(selected, contents)) do
        colors[role] = yaml_scalar(value, contents)
    end
    return colors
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
