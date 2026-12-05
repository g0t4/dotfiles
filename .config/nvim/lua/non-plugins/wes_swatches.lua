local M = {}
local api = vim.api
local ts = vim.treesitter
local namespace = api.nvim_create_namespace("wes.rgb")
M.priority = vim.hl.priorities.user

function M.each(buf, tree, first, last, emit)
    local query = ts.query.get("yaml", "wes_swatches")
    if not query or not tree then
        return
    end
    for _, node in query:iter_captures(tree:root(), buf, first, last) do
        local bg = node:byte_length() == 9 and ts.get_node_text(node, buf):match("^.#(%x%x%x%x%x%x).$")
        if bg then
            local red, green, blue = tonumber(bg:sub(1, 2), 16), tonumber(bg:sub(3, 4), 16), tonumber(bg:sub(5, 6), 16)
            local fg = 299 * red + 587 * green + 114 * blue >= 128000 and "#000000" or "#ffffff"
            local row, col = node:start()
            emit(row, col + 1, fg, "#" .. bg:lower())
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
