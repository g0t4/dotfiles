local M = {}
local api = vim.api
local review_namespace = api.nvim_create_namespace("clanker_pair_review")
local reviewed_buffers = {}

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

local function git_blob(root, revision, path)
    local result = vim.system({ "git", "show", revision .. ":" .. path }, { cwd = root }):wait()
    if result.code == 0 then
        return result.stdout
    end
end

local function review_buffer(args, buf, views)
    local path = api.nvim_buf_get_name(buf)
    local prefix = args.root .. "/"
    if path:sub(1, #prefix) ~= prefix or vim.bo[buf].modified then
        return 0
    end
    local relative = path:sub(#prefix + 1)
    local after = git_blob(args.root, args.commit, relative)
    if not after or after:find("\0", 1, true) then
        return 0
    end
    local separator = ({ dos = "\r\n", mac = "\r" })[vim.bo[buf].fileformat] or "\n"
    local contents = table.concat(api.nvim_buf_get_lines(buf, 0, -1, false), separator)
    if vim.bo[buf].endofline then
        contents = contents .. separator
    end
    if after ~= contents then
        return 0
    end

    local before = git_blob(args.root, args.commit .. "^1", relative) or ""
    if before:find("\0", 1, true) then
        return 0
    end
    before = before:gsub(separator, "\n")
    after = after:gsub(separator, "\n")
    local hidden = 0
    local hunks = vim.diff(before, after, { result_type = "indices" })
    local old_lines = vim.split(before, "\n", { plain = true })
    local new_lines = vim.split(after, "\n", { plain = true })
    local review = { tick = api.nvim_buf_get_changedtick(buf), hunks = {} }
    for _, hunk in ipairs(hunks) do
        local old_first, old_count, first, new_count = unpack(hunk)
        table.insert(review.hunks, {
            removed = { lines = old_count > 0 and vim.list_slice(old_lines, old_first, old_first + old_count - 1) or {} },
            added = { start = first, lines = new_count > 0 and vim.list_slice(new_lines, first, first + new_count - 1) or {} },
            vend = first + math.max(new_count - 1, 0),
        })
        if new_count > 0 then
            for offset = 0, new_count - 1 do
                api.nvim_buf_set_extmark(buf, review_namespace, first + offset - 1, 0, {
                    line_hl_group = offset < old_count and "ClankerPairModified" or "ClankerPairAdded",
                })
            end
            local last = first + new_count - 1
            if not vim.iter(views):any(function(view)
                return first <= view.last and last >= view.first
            end) then
                hidden = hidden + 1
            end
        end
    end
    if #review.hunks > 0 then
        reviewed_buffers[buf] = review
    end
    return hidden
end

function M.review_hunks(buf)
    if buf == 0 then
        buf = api.nvim_get_current_buf()
    end
    local review = reviewed_buffers[buf]
    if review and review.tick == api.nvim_buf_get_changedtick(buf) then
        return review.hunks
    end
end

function M.review_commit(args)
    local result = M.reload()
    vim.cmd.redraw()
    for buf in pairs(reviewed_buffers) do
        if api.nvim_buf_is_valid(buf) then
            api.nvim_buf_clear_namespace(buf, review_namespace, 0, -1)
        end
    end
    reviewed_buffers = {}

    local dark = vim.o.background == "dark"
    api.nvim_set_hl(0, "ClankerPairAdded", { bg = dark and "#203e2b" or "#d8efdc", default = true })
    api.nvim_set_hl(0, "ClankerPairModified", { bg = dark and "#223950" or "#d9eaf8", default = true })

    local buffers = {}
    for _, win in ipairs(windows()) do
        local buf = api.nvim_win_get_buf(win)
        if vim.bo[buf].buftype == "" then
            buffers[buf] = buffers[buf] or {}
            table.insert(buffers[buf], api.nvim_win_call(win, function()
                return { first = vim.fn.line("w0"), last = vim.fn.line("w$") }
            end))
        end
    end
    local hidden = 0
    for buf, views in pairs(buffers) do
        hidden = hidden + review_buffer(args, buf, views)
    end
    if hidden > 0 then
        M.notify({ text = hidden == 1 and "1 change outside the view" or hidden .. " changes outside the view" })
    end
    result.offscreen = hidden
    return result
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
