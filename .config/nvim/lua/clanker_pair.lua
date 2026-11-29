local M = {}
local api = vim.api

local function windows()
    return vim.tbl_filter(function(win)
        return api.nvim_win_get_config(win).relative == ""
    end, api.nvim_tabpage_list_wins(0))
end

function M.visible()
    local result = {}
    for _, win in ipairs(windows()) do
        local buf = api.nvim_win_get_buf(win)
        local item = {
            window = win, buffer = buf, active = win == api.nvim_get_current_win(),
            path = api.nvim_buf_get_name(buf), modified = vim.bo[buf].modified,
            cursor = api.nvim_win_get_cursor(win), lines = {},
        }
        api.nvim_win_call(win, function()
            item.first = vim.fn.line("w0")
            item.last = vim.fn.line("w$")
            local line = item.first
            while line <= item.last do
                local fold = vim.fn.foldclosedend(line)
                table.insert(item.lines, { line, api.nvim_buf_get_lines(buf, line - 1, line, false)[1] })
                line = math.max(line, fold) + 1
            end
        end)
        table.insert(result, item)
    end
    return result
end

function M.reload()
    local seen, refreshed, unsaved = {}, {}, {}
    for _, win in ipairs(windows()) do
        local buf = api.nvim_win_get_buf(win)
        local path = api.nvim_buf_get_name(buf)
        if not seen[buf] and vim.bo[buf].buftype == "" and path ~= "" then
            seen[buf] = true
            if vim.bo[buf].modified then
                table.insert(unsaved, path)
            else
                api.nvim_buf_call(buf, function()
                    local saved = vim.bo[buf].autoread
                    vim.bo[buf].autoread = true
                    local ok, err = pcall(vim.cmd.checktime, tostring(buf))
                    vim.bo[buf].autoread = saved
                    if not ok then error(err) end
                end)
                table.insert(refreshed, path)
            end
        end
    end
    return { checked = refreshed, unsaved = unsaved }
end

function M.focus(args)
    assert(args.line >= 1, "Line numbers start at 1")
    assert(vim.fn.filereadable(args.path) == 1, "File does not exist")
    local existing = vim.fn.bufnr(args.path)
    for _, win in ipairs(windows()) do
        if api.nvim_win_get_buf(win) == existing then
            api.nvim_set_current_win(win)
            break
        end
    end
    if api.nvim_get_current_buf() ~= existing then
        api.nvim_cmd({ cmd = "edit", args = { args.path } }, {})
    end
    api.nvim_win_set_cursor(0, { math.min(args.line, api.nvim_buf_line_count(0)), 0 })
    vim.cmd("normal! zz")
    return "View moved. Wait for Wes."
end

function M.notify(args)
    vim.notify(args.text, vim.log.levels.INFO, { title = "Clanker" })
    return "Delivered"
end

return M
