local M = {}
local api = vim.api
local namespace = api.nvim_create_namespace("wes.syntax_inspector")

local function range_key(node)
    local kind = node:named() and node:type() or string.format("%q", node:type()):gsub("\n", "n")
    local row, col, end_row, end_col = node:range()
    return ("%d:%d:%d:%d:%s"):format(row, col, end_row, end_col, kind)
end

local function capture_index(buf, language)
    local parser = assert(vim.treesitter.get_parser(buf, language))
    local index = {}
    local seen = {}
    parser:parse(true)
    parser:for_each_tree(function(tree, language_tree)
        local lang = language_tree:lang()
        local query = vim.treesitter.query.get(lang, "highlights")
        if not query then
            return
        end
        for id, node, metadata in query:iter_captures(tree:root(), buf) do
            local name = query.captures[id]
            if name:sub(1, 1) ~= "_" then
                local key = range_key(node)
                local group = "@" .. name .. "." .. lang
                local priority = tonumber(metadata.priority or (metadata[id] or {}).priority)
                    or vim.hl.priorities.treesitter
                local identity = ("%s:%s:%d"):format(key, group, priority)
                if not seen[identity] then
                    seen[identity] = true
                    index[key] = index[key] or {}
                    table.insert(index[key], { name = "@" .. name, group = group, priority = priority, lang = lang })
                end
            end
        end
    end)
    return index
end

local function matches_for_line(line, index)
    local label, row, col, end_row, end_col, lang =
        line:match("^(.-) ; %[(%d+), (%d+)%] %- %[(%d+), (%d+)%]%s*(%S*)$")
    if not label then
        return
    end
    local annotation_col = #label
    local display_width = vim.fn.strdisplaywidth(label)
    -- InspectTree renders the field name before the node type, if it has one.
    label = label:gsub("^%s+", ""):gsub("^[%w_]+: ", "")
    local kind = label:match('^(".*")') or label:match("^%(([^%s%)]+)")
    if not kind then
        return
    end
    local matches = index[table.concat({ row, col, end_row, end_col, kind }, ":")]
    if matches and lang ~= "" then
        matches = vim.tbl_filter(function(match)
            return match.lang == lang
        end, matches)
    end
    if matches and #matches > 0 then
        return { matches = matches, col = annotation_col, width = display_width }
    end
end

local function attach(source_buf, tree_win, language)
    local tree_buf = api.nvim_win_get_buf(tree_win)
    local rows = {}
    local selected
    local pending = false

    local function draw(row, details)
        local annotation = rows[row]
        if not annotation then
            return
        end
        local chunks = {}
        local overflow = {}
        local width = details and (api.nvim_win_get_width(tree_win) - vim.fn.getwininfo(tree_win)[1].textoff)
            or math.huge
        local used = annotation.width
        for _, match in ipairs(annotation.matches) do
            local label = { match.name, match.group }
            local priority = (" [%d]"):format(match.priority)
            local length = 2 + #match.name + (details and #priority or 0)
            if details and (#overflow > 0 or used + length > width) then
                local indent = math.max(0, math.min(annotation.width + 2, math.floor(width / 3), width - length))
                overflow[#overflow + 1] = { { string.rep(" ", indent) }, label, { priority, "Comment" } }
            else
                chunks[#chunks + 1] = { "  " }
                chunks[#chunks + 1] = label
                if details then
                    chunks[#chunks + 1] = { priority, "Comment" }
                end
                used = used + length
            end
        end
        api.nvim_buf_set_extmark(tree_buf, namespace, row - 1, annotation.col, {
            id = row,
            virt_text = chunks,
            virt_text_pos = "inline",
            virt_lines = overflow,
        })
    end

    local function select_row()
        if not api.nvim_win_is_valid(tree_win) then
            return true
        end
        if pending then
            return
        end
        local row = api.nvim_win_get_cursor(tree_win)[1]
        if row ~= selected then
            draw(selected, false)
            draw(row, true)
            selected = row
        end
    end

    local function refresh()
        if not api.nvim_win_is_valid(tree_win) or not api.nvim_buf_is_loaded(source_buf) then
            return
        end
        local index = capture_index(source_buf, language)
        rows = {}
        selected = api.nvim_win_get_cursor(tree_win)[1]
        api.nvim_buf_clear_namespace(tree_buf, namespace, 0, -1)
        for row, line in ipairs(api.nvim_buf_get_lines(tree_buf, 0, -1, false)) do
            rows[row] = matches_for_line(line, index)
            draw(row, row == selected)
        end
    end

    api.nvim_buf_attach(tree_buf, false, {
        on_lines = function()
            if not pending then
                pending = true
                vim.schedule(function()
                    pending = false
                    refresh()
                end)
            end
        end,
    })
    api.nvim_create_autocmd("CursorMoved", {
        buffer = tree_buf,
        callback = select_row,
    })
    local source_cursor_autocmd = api.nvim_create_autocmd("CursorMoved", {
        buffer = source_buf,
        callback = select_row,
    })
    local resize_autocmd = api.nvim_create_autocmd("WinResized", {
        callback = function()
            if not pending and api.nvim_win_is_valid(tree_win) then
                draw(selected, true)
            end
        end,
    })
    api.nvim_create_autocmd("BufWipeout", {
        buffer = tree_buf,
        once = true,
        callback = function()
            pcall(api.nvim_del_autocmd, source_cursor_autocmd)
            api.nvim_del_autocmd(resize_autocmd)
        end,
    })
    refresh()
end

local function open(cmd)
    local source_win = api.nvim_get_current_win()
    local source_buf = api.nvim_get_current_buf()
    local opts = { lang = cmd.fargs[1] }
    if cmd.mods ~= "" or cmd.count ~= 0 then
        local width = cmd.count ~= 0 and cmd.count or ""
        local split = cmd.mods ~= "" and "new" or "vnew"
        opts.command = ("%s %s%s"):format(cmd.mods, width, split)
    end
    vim.treesitter.inspect_tree(opts)
    local tree_win = api.nvim_get_current_win()
    if tree_win ~= source_win then
        attach(source_buf, tree_win, opts.lang)
    end
end

function M.setup()
    api.nvim_create_user_command("InspectTree", open, {
        count = true,
        nargs = "?",
        desc = "Inspect the syntax tree and its highlight captures",
    })
    api.nvim_create_user_command("Inspect", function(cmd)
        if cmd.bang then
            vim.print(vim.inspect_pos())
        else
            open(cmd)
        end
    end, { bang = true, desc = "Inspect the syntax tree and its highlight captures" })
end

return M
