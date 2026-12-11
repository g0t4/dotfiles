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
    func = { "function", "function.method", "markup.link", "markup.link.label" },
    function_call = { "function.call", "function.method.call" },
    type = { "type", "type.definition", "type.builtin", "constructor", "markup.strong", "tag" },
    string = { "string", "string.regexp", "string.special", "string.special.path", "string.special.url" },
    number = { "number", "number.float" },
    builtin = {
        "constant.builtin", "function.builtin", "module.builtin",
        "markup.italic", "markup.list.checked", "markup.raw", "markup.raw.block",
    },
    decorator = { "attribute", "attribute.builtin", "constant.macro", "function.macro", "keyword.directive", "tag.attribute" },
    operator = { "operator" },
    punctuation = { "punctuation.bracket", "punctuation.delimiter", "markup.list", "tag.delimiter" },
    escape = { "string.escape", "string.special.symbol" },
    error = { "error" },
    -- assignment: LHS write targets, captured by queries/lua/highlights.scm
    -- and queries/python/highlights.scm (@variable.assignment)
    assignment = { "variable.assignment" },
    diff_add = { "diff.plus" },
    diff_delete = { "diff.minus" },
    diff_header = { "diff.header" },
    diff_hunk = { "diff.delta" },
}

local fallback_roles = {
    function_call = "func",
    diff_add = "string",
    diff_delete = "error",
    diff_header = "func",
    diff_hunk = "builtin",
}

---@class CommentAnnotation
---@field capture string -- capture name suffix after "@comment_" (queries/*/highlights.scm)
---@field role? string -- palette.yaml role supplying the color
---@field badge? boolean -- "bang" marker: filled badge (role color as background)
---@field attributes? table<string, boolean> -- extra attrs for uncolored annotations
---@type CommentAnnotation[]
-- Comment annotations are language agnostic captures (no ".<language>" suffix),
-- so unlike `apply` they are not derived from a capture map per language.
local comment_annotations = {
    { capture = "todo", role = "comment_todo" },
    { capture = "asterisks", role = "comment_section" },
    { capture = "prn", role = "comment_fyi" },
    { capture = "single_bang", role = "comment_warning" },
    { capture = "single_question", role = "comment_question" },
    -- "bang" markers reuse their plain sibling's role, inverted into a badge
    { capture = "todo_bang", role = "comment_todo", badge = true },
    { capture = "asterisks_bang", role = "comment_section", badge = true },
    { capture = "prn_bang", role = "comment_fyi", badge = true },
    { capture = "triple_bang", role = "comment_warning", badge = true },
    { capture = "triple_question", role = "comment_question", badge = true },
    -- cell dividers (iron.nvim REPL notebooks) are structural only: coloring them
    -- would compete with the annotations above.
    { capture = "cell_divider", attributes = { underline = true } },
    { capture = "cell_divider_bang", attributes = { bold = true, underline = true } },
}

--- Used when a theme omits a comment role, so an annotation never silently
--- loses its color (these are the same values the palette ships with).
---@type table<string, string>
local default_comment_annotation_colors = {
    comment_todo = "#e5c07b", -- amber: warm, distinct from tan type/escape
    comment_section = "#d091c9", -- orchid: distinct from keyword purple
    comment_fyi = "#86d0a8", -- mint green: distinct from string's olive green
    comment_warning = "#e0697e", -- rose red: distinct from error
    comment_question = "#7cc4e0", -- sky blue: distinct from func blue
}

--- Highlights @comment_* captures from the palette's comment_* roles.
---@param colors table<string, string> palette colors from M.load_palette()
function M.apply_comment_annotations(colors)
    -- badge foreground is the palette background: a badge looks cut out of the
    -- editor instead of stickered on top of it.
    local badge_fg = colors.background or "#1f2229"
    for _, annotation in ipairs(comment_annotations) do
        local color
        if annotation.role then
            color = colors[annotation.role] or default_comment_annotation_colors[annotation.role]
            assert(color, "No color for comment annotation role: " .. annotation.role)
        end
        local attrs = vim.tbl_extend(
            "keep",
            annotation.attributes or {},
            annotation.badge and { bg = color, fg = badge_fg, bold = true } or { fg = color }
        )
        vim.api.nvim_set_hl(0, "@comment_" .. annotation.capture, attrs)
    end
end

local overrides = {
    lua = {
        punctuation = { "constructor" },
    },
    python = {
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
                local color = colors[role] or colors[fallback_roles[role]]
                for _, capture in ipairs(captures) do
                    api.nvim_set_hl(0, "@" .. capture .. "." .. language, { fg = color })
                end
            end
        end
    end
end

--- Reverse of `common` and the per-language overrides: capture -> palette role.
--- Overrides win over the shared mapping, and for captures shared between
--- languages the last language processed wins (only affects color choice).
---@type table<string, string> | nil
local capture_roles
---@return table<string, string>
local function get_capture_roles()
    if capture_roles then
        return capture_roles
    end
    capture_roles = {}
    for role, captures in pairs(common) do
        for _, capture in ipairs(captures) do
            capture_roles[capture] = role
        end
    end
    for _, language_overrides in pairs(overrides) do
        for role, captures in pairs(language_overrides) do
            for _, capture in ipairs(captures) do
                capture_roles[capture] = role
            end
        end
    end
    return capture_roles
end

--- Colors a treesitter capture with its palette role's color, so a capture is
--- colored consistently with how it appears in code. Tries the full capture
--- name first, then strips dot-separated suffixes, so captures with a
--- ".<language>" suffix ("section_header.toml") or deeper nesting
--- ("comment.documentation") still match a role.
---@param colors table<string, string> palette colors from M.load_palette()
---@param capture string e.g. "@section_header.toml" (leading "@" optional)
---@return string|nil hex color when the capture matches a palette role
function M.color_for_capture(colors, capture)
    local name = capture:gsub("^@", "")
    local role = get_capture_roles()[name]
    while role == nil and name:find(".", 1, true) do
        name = name:match("^(.*)%.[^%.]+$")
        role = get_capture_roles()[name]
    end
    if role then
        return colors[role] or colors[fallback_roles[role]]
    end
end

return M
