local M = {}
local api = vim.api
local namespace = api.nvim_create_namespace("wes.syntax_inspector")
local messages = require("devtools.messages")
local ansi = require("devtools.ansi")
local wes_colors = require("non-plugins.wes_syntax_colors")

local function range_key(node)
    local kind = node:named() and node:type() or string.format("%q", node:type()):gsub("\n", "n")
    local row, col, end_row, end_col = node:range()
    return ("%d:%d:%d:%d:%s"):format(row, col, end_row, end_col, kind)
end

local function capture_index(buf, language, preview)
    local parser = assert(vim.treesitter.get_parser(buf, language))
    local index = {}
    local seen = {}
    parser:parse(true)
    parser:for_each_tree(function(tree, language_tree)
        local lang = language_tree:lang()
        local query
        if preview then
            query = lang == preview.lang and preview.query or nil
        else
            query = vim.treesitter.query.get(lang, "highlights")
        end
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
                    table.insert(index[key], {
                        name = "@" .. name,
                        group = preview and "DiagnosticVirtualTextHint" or group,
                        priority = priority,
                        lang = lang,
                        preview = preview ~= nil,
                    })
                end
            end
        end
    end)
    return index
end

local function matches_for_line(line, index, preview_index)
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
    local key = table.concat({ row, col, end_row, end_col, kind }, ":")
    local matches = index[key]
    if preview_index[key] then
        matches = vim.list_extend(vim.list_extend({}, matches or {}), preview_index[key])
    end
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
    local installed_index, installed_tick
    local preview_buf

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
            local preview_label = match.preview and "preview " or ""
            local prefix = "  " .. preview_label
            local label = { match.name, match.group }
            local priority = details and not match.preview and (" [%d]"):format(match.priority) or ""
            local length = #prefix + #match.name + #priority
            if details and (#overflow > 0 or used + length > width) then
                local indent = math.max(0, math.min(annotation.width + 2, math.floor(width / 3), width - length))
                overflow[#overflow + 1] = {
                    { string.rep(" ", indent) .. preview_label, "Comment" },
                    label,
                    { priority, "Comment" },
                }
            else
                chunks[#chunks + 1] = { prefix, "Comment" }
                chunks[#chunks + 1] = label
                if priority ~= "" then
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
        local source_tick = api.nvim_buf_get_changedtick(source_buf)
        if source_tick ~= installed_tick then
            installed_index = capture_index(source_buf, language)
            installed_tick = source_tick
        end
        local preview_index = {}
        if preview_buf and api.nvim_buf_is_loaded(preview_buf) then
            local lang = vim.fs.basename(vim.fs.dirname(api.nvim_buf_get_name(preview_buf)))
            local text = table.concat(api.nvim_buf_get_lines(preview_buf, 0, -1, false), "\n")
            local ok, query = pcall(vim.treesitter.query.parse, lang, text)
            if ok then
                preview_index = capture_index(source_buf, language, { lang = lang, query = query })
            end
        end
        rows = {}
        selected = api.nvim_win_get_cursor(tree_win)[1]
        api.nvim_buf_clear_namespace(tree_buf, namespace, 0, -1)
        for row, line in ipairs(api.nvim_buf_get_lines(tree_buf, 0, -1, false)) do
            rows[row] = matches_for_line(line, installed_index, preview_index)
            draw(row, row == selected)
        end
    end

    local function schedule_refresh()
        if not pending then
            pending = true
            vim.schedule(function()
                pending = false
                refresh()
            end)
        end
    end

    local function watch_preview()
        local query_win = vim.b[source_buf].dev_edit
        local buf = query_win and api.nvim_win_is_valid(query_win) and api.nvim_win_get_buf(query_win)
        if not buf or buf == preview_buf then
            return
        end
        if vim.fs.basename(api.nvim_buf_get_name(buf)) ~= "query_editor.scm" then
            return
        end
        preview_buf = buf
        api.nvim_buf_attach(buf, false, {
            on_lines = function()
                if not api.nvim_win_is_valid(tree_win) then
                    return true
                end
                schedule_refresh()
            end,
            on_detach = function()
                if preview_buf == buf then
                    preview_buf = nil
                    schedule_refresh()
                end
            end,
        })
        schedule_refresh()
    end

    api.nvim_buf_attach(tree_buf, false, {
        on_lines = schedule_refresh,
    })
    for _, mapping in ipairs(api.nvim_buf_get_keymap(tree_buf, "n")) do
        if mapping.lhs == "o" and mapping.callback then
            vim.keymap.set("n", "o", function()
                mapping.callback()
                watch_preview()
            end, { buffer = tree_buf, nowait = true, desc = mapping.desc })
            break
        end
    end
    vim.keymap.set("n", "r", function()
        installed_tick = nil
        watch_preview()
        schedule_refresh()
    end, { buffer = tree_buf, desc = "Refresh highlight and preview captures" })
    watch_preview()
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

---@param group string
---@return string|nil hex e.g. "00ff7f" for the highlight group's foreground color
local function highlight_hex(group)
    local ok, hl = pcall(vim.api.nvim_get_hl, 0, { name = group, link = true })
    if not ok or type(hl) ~= "table" or hl.fg == nil then
        return nil
    end
    return ("%06x"):format(hl.fg)
end

---@param palette table<string, string>
---@param group string
---@return string|nil hex digits (no "#") for the group, nil when no color is known
local function hex_for_group(palette, group)
    -- palette role colors keep captures consistent with how they are colored
    -- in code; non-capture groups (e.g. "Type") fall back to their own fg
    local hex = wes_colors.color_for_capture(palette, group) or highlight_hex(group)
    if hex then
        -- palette colors are "#rrggbb", rgb_hex wants bare "rrggbb"
        return (hex:gsub("#", ""))
    end
    return nil
end

---@param palette table<string, string>
---@param text string
---@param group string|nil
---@return string text, ANSI-colored when the group has a known color
local function colored(palette, text, group)
    local hex = group and hex_for_group(palette, group)
    if hex then
        return ansi.rgb_hex(text, hex)
    end
    return text
end

---@return string|nil treesitter node description at the cursor: type + first-line text
local function node_description()
    local ok, node = pcall(vim.treesitter.get_node)
    if not ok or node == nil then
        return nil
    end
    local text = vim.treesitter.get_node_text(node, 0)
    -- first line only, trimmed, truncated: headers stay on one line
    local first_line = text:match("^[^\n]*") or text
    first_line = first_line:gsub("^%s+", ""):gsub("%s+$", "")
    if vim.fn.strdisplaywidth(first_line) > 40 then
        first_line = vim.fn.strcharpart(first_line, 0, 40) .. "…"
    end
    return ('%s "%s"'):format(node:type(), first_line)
end

--- Segments each run in the messages buffer: green "----- text -----" header
--- (devtools.messages.header) showing the command, cursor position (0-based
--- row:col), and the target node, so repeated runs stay distinguishable.
---@param label string
local function write_header(label)
    local row, col = unpack(vim.api.nvim_win_get_cursor(0))
    -- 0-based row to match treesitter/inspect_pos (clamp: headless test
    -- windows can report row 0)
    local row_base0 = math.max(row - 1, 0)
    local desc = ("%s %d:%d"):format(label, row_base0, col)
    local node = node_description()
    if node then
        desc = desc .. " " .. node
    end
    messages.header(desc)
end

local function inspect(cmd)
    write_header(cmd.bang and "Inspect!" or "Inspect")
    local details = vim.inspect(vim.inspect_pos())
    local chunks = {}
    local offset = 1
    for field, start, group, finish in details:gmatch('([%w_]+) = "()([@%w_.-]+)()"') do
        if field == "hl_group" or field == "hl_group_link" then
            chunks[#chunks + 1] = { details:sub(offset, start - 1) }
            chunks[#chunks + 1] = { group, group }
            offset = finish
        end
    end
    chunks[#chunks + 1] = { details:sub(offset) }

    -- FYI the messages buffer is a terminal buffer: text is sent through a channel,
    -- so highlighting must be ANSI colors instead of nvim highlight chunks
    local palette = wes_colors.load_palette()
    local parts = {}
    for _, chunk in ipairs(chunks) do
        parts[#parts + 1] = colored(palette, chunk[1], chunk[2])
    end

    messages.ensure_open()
    messages.append(table.concat(parts))
end

-- FYI labels are padded to this width so values line up in the messages buffer
local COMPACT_LABEL_WIDTH = 12

local function inspect_compact()
    write_header("InspectCompact")
    local pos = vim.inspect_pos()
    local palette = wes_colors.load_palette()
    local lines = {}

    ---@param label string
    ---@param parts string[]
    local function add_line(label, parts)
        local padding = string.rep(" ", COMPACT_LABEL_WIDTH - #label)
        lines[#lines + 1] = label .. padding .. table.concat(parts, "  ")
    end

    -- extmarks: show the color influence, skip the myopic col/end_col/id/ns args
    for _, extmark in ipairs(pos.extmarks) do
        local opts = extmark.opts or {}
        local parts = { colored(palette, tostring(opts.hl_group or "?"), opts.hl_group) }
        if opts.priority then
            parts[#parts + 1] = "priority=" .. tostring(opts.priority)
        end
        add_line("extmark:", parts)
    end

    -- treesitter: show capture/lang, skip id/pattern_id/metadata
    for _, entry in ipairs(pos.treesitter) do
        local parts = { colored(palette, entry.hl_group or "?", entry.hl_group) }
        parts[#parts + 1] = "capture=" .. tostring(entry.capture)
        if entry.lang then
            parts[#parts + 1] = "lang=" .. entry.lang
        end
        if entry.hl_group_link and entry.hl_group_link ~= entry.hl_group then
            parts[#parts + 1] = "-> " .. colored(palette, entry.hl_group_link, entry.hl_group_link)
        end
        add_line("treesitter:", parts)
    end

    -- syntax/semantic_tokens are usually empty: skip trivial {} args entirely
    for _, entry in ipairs(pos.syntax) do
        add_line("syntax:", { colored(palette, tostring(entry.hl_group or "?"), entry.hl_group) })
    end
    for _, entry in ipairs(pos.semantic_tokens) do
        add_line("semantic:", { colored(palette, tostring(entry.hl_group or "?"), entry.hl_group) })
    end

    if #lines == 0 then
        lines[#lines + 1] = "no color influences at the cursor"
    end

    messages.ensure_open()
    messages.append(table.concat(lines, "\n"))
end

function M.setup()
    api.nvim_create_user_command("InspectTree", open, {
        count = true,
        nargs = "?",
        desc = "Inspect the syntax tree and its highlight captures",
    })
    api.nvim_create_user_command("Inspect", inspect, {
        bang = true,
        desc = "Inspect highlight groups and their metadata at the cursor",
    })
    api.nvim_create_user_command("InspectCompact", inspect_compact, {
        desc = "Compact summary of the color influences at the cursor",
    })
end

return M
