local input = vim.json.decode(io.read("*a"))
local api = vim.api
local buf = api.nvim_get_current_buf()
local language = input.language

local function emit(result)
    io.stdout:write(vim.json.encode(result))
end

local files = vim.treesitter.query.get_files(language, "highlights")
if #files == 0 then
    return emit({ reason = "Neovim has no highlight queries", query_files = files })
end
local loaded, parser = pcall(vim.treesitter.language.add, language)
if not loaded or not parser then
    return emit({ reason = "Neovim has no parser", query_files = files })
end
local compiled, query = pcall(vim.treesitter.query.get, language, "highlights")
if not compiled then
    return emit({ reason = tostring(query), query_files = files })
end
if not query then
    return emit({ reason = "Neovim has no active highlight query", query_files = files })
end

local ok, wes = pcall(require, "non-plugins.wes_syntax_colors")
if ok then
    wes.apply(input.colors)
end

local lines = vim.split(input.source, "\n", { plain = true })
if #lines > 1 and lines[#lines] == "" then
    table.remove(lines)
end
api.nvim_buf_set_lines(buf, 0, -1, false, lines)
local root = vim.treesitter.get_parser(buf, language):parse()[1]:root()

local function foreground(capture)
    for _, suffix in ipairs({ "." .. language, "" }) do
        local name = capture
        while name do
            local color = vim.fn.synIDattr(vim.fn.synIDtrans(vim.fn.hlID("@" .. name .. suffix)), "fg#", "gui")
            if color:match("^#%x%x%x%x%x%x$") then
                return color
            end
            name = name:match("^(.+)%.[^.]+$")
        end
    end
    return false
end

local colors = {}
local spans = {}
local offsets = { [0] = 0 }
for index, line in ipairs(lines) do
    offsets[index] = offsets[index - 1] + #line + 1
end
for id, node, metadata in query:iter_captures(root, buf) do
    local capture = query.captures[id]
    if capture:sub(1, 1) ~= "_" and capture ~= "spell" and capture ~= "nospell" then
        local range = vim.treesitter.get_range(node, buf, metadata[id])
        local priority = tonumber(metadata.priority or (metadata[id] or {}).priority) or vim.hl.priorities.treesitter
        if colors[capture] == nil then
            colors[capture] = foreground(capture)
        end
        local start_line, end_line = offsets[range[1]], offsets[range[4]]
        if colors[capture] and start_line and end_line then
            spans[#spans + 1] = {
                start_line + range[2], math.min(end_line + range[5], #input.source),
                priority, capture, colors[capture],
            }
        end
    end
end
emit({ query_files = files, spans = spans })
