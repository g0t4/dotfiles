local M = {}
local api = vim.api
local ts = vim.treesitter
local namespace = api.nvim_create_namespace("wes.rgb")
M.priority = vim.hl.priorities.user

local function scan(line, row, first, last, emit)
    local text = line:sub(first + 1, last)
    local pos = 1
    while true do
        local start, finish, hex = text:find("#(%x%x%x%x%x%x)", pos)
        if not start then
            return
        end
        local col = first + start - 1
        local after = first + finish + 1
        if (col == 0 or not line:sub(col, col):match("[%w_]")) and not line:sub(after, after):match("[%w_]") then
            local red, green, blue = tonumber(hex:sub(1, 2), 16), tonumber(hex:sub(3, 4), 16), tonumber(hex:sub(5, 6), 16)
            local fg = 299 * red + 587 * green + 114 * blue >= 128000 and "#000000" or "#ffffff"
            emit(row, col, fg, "#" .. hex:lower())
        end
        pos = finish + 1
    end
end

function M.each(buf, tree, first, last, emit)
    local query = ts.query.get("yaml", "wes_swatches")
    if not query or not tree then
        return
    end
    first = first or 0
    local lines = api.nvim_buf_get_lines(buf, first, last or -1, false)
    last = first + #lines
    for _, node in query:iter_captures(tree:root(), buf, first, last) do
        local start_row, start_col, end_row, end_col = node:range()
        for row = math.max(start_row, first), math.min(end_row, last - 1) do
            local line = lines[row - first + 1]
            local from = row == start_row and start_col or 0
            local to = row == end_row and end_col or #line
            if to - from >= 7 then
                scan(line, row, from, to, emit)
            end
        end
    end
end

function M.setup()
    local groups = {}
    api.nvim_create_autocmd("ColorScheme", {
        callback = function()
            groups = {}
        end,
    })
    api.nvim_set_decoration_provider(namespace, {
        on_win = function(_, _, buf, first, last)
            if vim.bo[buf].filetype ~= "yaml" then
                return false
            end
            local parser = ts.get_parser(buf, "yaml", { error = false })
            if not parser then
                return false
            end
            M.each(buf, parser:parse()[1], first, last, function(row, col, fg, bg)
                local name = "WesRGB_" .. bg:sub(2)
                if not groups[name] then
                    api.nvim_set_hl(0, name, { fg = fg, bg = bg })
                    groups[name] = true
                end
                api.nvim_buf_set_extmark(buf, namespace, row, col, {
                    end_col = col + 7,
                    hl_group = name,
                    priority = M.priority,
                    ephemeral = true,
                })
            end)
            return false
        end,
    })
end

return M
