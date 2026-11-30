local M = {}
local api = vim.api
local review_namespace = api.nvim_create_namespace("clanker_pair_review")
local reviewed_buffers = {}
local snapshots = {}
local flip_key = "<F4>"

local function windows()
    return vim.tbl_filter(function(win)
        return api.nvim_win_get_config(win).relative == ""
    end, api.nvim_tabpage_list_wins(0))
end

local function restore_forward(win)
    local buf = api.nvim_win_get_buf(win)
    local snapshot = snapshots[buf]
    if snapshot and api.nvim_buf_is_valid(snapshot.source) then
        api.nvim_win_set_buf(win, snapshot.source)
        api.nvim_win_call(win, function()
            vim.fn.winrestview(snapshot.view)
        end)
        return true
    end
    return false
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
        local snapshot = snapshots[buf]
        if snapshot and api.nvim_buf_is_valid(snapshot.source) then
            item.path = api.nvim_buf_get_name(snapshot.source)
            item.review_direction = snapshot.direction
            item.historical = true
        end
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
        restore_forward(win)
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

local function mark_lines(buf, first, old_count, new_count)
    for offset = 0, new_count - 1 do
        api.nvim_buf_set_extmark(buf, review_namespace, first + offset - 1, 0, {
            line_hl_group = offset < old_count and "ClankerPairModified" or "ClankerPairAdded",
        })
    end
end

local function set_review_colors()
    local dark = vim.o.background == "dark"
    api.nvim_set_hl(0, "ClankerPairAdded", { bg = dark and "#203e2b" or "#d8efdc", default = true })
    api.nvim_set_hl(0, "ClankerPairModified", { bg = dark and "#223950" or "#d9eaf8", default = true })
end

local function map_flip(buf)
    vim.keymap.set("n", flip_key, function() M.flip_review() end, {
        buffer = buf, desc = "Flip Clanker review direction",
    })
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
    local review = {
        tick = api.nvim_buf_get_changedtick(buf), hunks = {}, before = before, after = after, commit = args.commit,
    }
    for _, hunk in ipairs(hunks) do
        local old_first, old_count, first, new_count = unpack(hunk)
        table.insert(review.hunks, {
            removed = { lines = old_count > 0 and vim.list_slice(old_lines, old_first, old_first + old_count - 1) or {} },
            added = { start = first, lines = new_count > 0 and vim.list_slice(new_lines, first, first + new_count - 1) or {} },
            vend = first + math.max(new_count - 1, 0),
        })
        if new_count > 0 then
            mark_lines(buf, first, old_count, new_count)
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
        map_flip(buf)
    end
    return hidden
end

local function show_snapshot(snapshot, view, target)
    local win = api.nvim_get_current_win()
    local review = snapshot.review
    local reversed = snapshot.direction == "before"
    local base = reversed and review.after or review.before
    local contents = reversed and review.before or review.after
    local buf = api.nvim_create_buf(false, true)
    local name = vim.fn.fnamemodify(snapshot.path or api.nvim_buf_get_name(snapshot.source), ":t")
    api.nvim_buf_set_name(buf, ("git-%s://%s/%d/%s"):format(snapshot.direction, review.commit:sub(1, 8), buf, name))
    vim.bo[buf].bufhidden = "wipe"
    local text = contents:gsub("\n$", "")
    api.nvim_buf_set_lines(buf, 0, -1, false, vim.split(text, "\n", { plain = true }))
    vim.bo[buf].filetype = vim.bo[snapshot.source].filetype
    vim.bo[buf].modifiable = false
    vim.bo[buf].readonly = true
    snapshots[buf] = snapshot
    api.nvim_create_autocmd("BufWipeout", {
        buffer = buf,
        callback = function() snapshots[buf] = nil end,
    })
    map_flip(buf)

    set_review_colors()
    local count = api.nvim_buf_line_count(buf)
    local hunks = vim.diff(base, contents, { result_type = "indices" })
    for _, hunk in ipairs(hunks) do
        local _, old_count, first, new_count = unpack(hunk)
        mark_lines(buf, first, old_count, new_count)
        if new_count < old_count then
            api.nvim_buf_set_extmark(buf, review_namespace, math.max(0, first + new_count - 1), 0, {
                sign_text = "−", sign_hl_group = "DiagnosticError",
            })
        end
    end
    api.nvim_win_set_buf(win, buf)
    if target then
        view = {
            lnum = math.min(count, math.max(1, target)),
            topline = math.max(1, view.topline + target - view.lnum),
        }
    end
    vim.fn.winrestview(view)
end

local function corresponding_line(before, after, line)
    local target = line
    for _, hunk in ipairs(vim.diff(before, after, { result_type = "indices" })) do
        local first, old_count, new_first, new_count = unpack(hunk)
        if line >= first + math.max(old_count, 1) then
            target = target + new_count - old_count
        elseif old_count > 0 and line >= first then
            return new_first + math.min(line - first, math.max(0, new_count - 1))
        end
    end
    return target
end

function M.flip_review()
    local buf = api.nvim_get_current_buf()
    local snapshot = snapshots[buf]
    if snapshot and snapshot.direction == "before" then
        if snapshot.history then
            show_snapshot(vim.tbl_extend("force", snapshot, { direction = "after" }), snapshot.after_view)
        else
            restore_forward(api.nvim_get_current_win())
        end
        return "after"
    end

    local view = vim.fn.winsaveview()
    if not snapshot then
        local review = reviewed_buffers[buf]
        if not review or review.tick ~= api.nvim_buf_get_changedtick(buf) then
            return "unavailable"
        end
        snapshot = { source = buf, view = view, review = review }
    end
    local review = snapshot.review
    local reversed = vim.tbl_extend("force", snapshot, { direction = "before", after_view = view })
    show_snapshot(reversed, view, corresponding_line(review.after, review.before, view.lnum))
    return "before"
end

local function file_history(buf)
    local path = api.nvim_buf_get_name(buf)
    if path == "" or vim.bo[buf].buftype ~= "" then
        return
    end
    local result = vim.system({ "git", "rev-parse", "--show-toplevel" }, { cwd = vim.fs.dirname(path) }):wait()
    if result.code ~= 0 then
        return
    end
    local root = result.stdout:gsub("\n$", "")
    local relative = vim.fs.relpath(root, path)
    if not relative then
        return
    end
    result = vim.system({
        "git", "--literal-pathspecs", "log", "--follow", "--format=%x00%H",
        "--name-status", "-z", "HEAD", "--", relative,
    }, { cwd = root }):wait()
    if result.code ~= 0 then
        return
    end

    local entries = {}
    local fields = vim.split(result.stdout, "\0", { plain = true })
    for i, field in ipairs(fields) do
        local commit = fields[i + 1]
        if field == "" and commit and commit:match("^[0-9a-f]+$") then
            local status = fields[i + 2] or ""
            local previous = relative
            if status:match("^\nR%d+$") and fields[i + 4] == relative then
                previous = fields[i + 3]
            end
            table.insert(entries, { commit = commit, path = relative, previous = previous })
            relative = previous
        end
    end
    return { root = root, entries = entries }
end

function M.step_history(offset)
    local win = api.nvim_get_current_win()
    local buf = api.nvim_win_get_buf(win)
    local snapshot = snapshots[buf]
    local source = snapshot and snapshot.source or buf
    local history = snapshot and snapshot.history
    local index = snapshot and snapshot.index or 0
    if not history then
        if offset < 0 then
            restore_forward(win)
            return "live"
        end
        history = file_history(source)
        if not history or #history.entries == 0 then
            M.notify({ text = "No Git history for this file" })
            return "unavailable"
        end
        local review = snapshot and snapshot.review or reviewed_buffers[source]
        if review and (snapshot or review.tick == api.nvim_buf_get_changedtick(source)) then
            for i, entry in ipairs(history.entries) do
                if entry.commit == review.commit then
                    index = i
                    break
                end
            end
        end
    end

    local next_index = index + offset
    if next_index < 1 then
        restore_forward(win)
        return "live"
    end
    local entry = history.entries[next_index]
    if not entry then
        M.notify({ text = "Oldest commit for this file" })
        return "oldest"
    end

    local before = git_blob(history.root, entry.commit .. "^1", entry.previous) or ""
    local after = git_blob(history.root, entry.commit, entry.path) or ""
    if before:find("\0", 1, true) or after:find("\0", 1, true) then
        M.notify({ text = "This commit contains a binary version of the file" })
        return "unavailable"
    end
    before = before:gsub("\r\n", "\n")
    after = after:gsub("\r\n", "\n")
    local view = vim.fn.winsaveview()
    local current = table.concat(api.nvim_buf_get_lines(buf, 0, -1, false), "\n") .. "\n"
    local target = corresponding_line(current, after, view.lnum)
    show_snapshot({
        source = source, view = snapshot and snapshot.view or view, direction = "after",
        index = next_index, history = history, path = entry.path,
        review = { commit = entry.commit, before = before, after = after },
    }, view, target)
    return entry.commit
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
            pcall(vim.keymap.del, "n", flip_key, { buffer = buf })
        end
    end
    reviewed_buffers = {}

    set_review_colors()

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
