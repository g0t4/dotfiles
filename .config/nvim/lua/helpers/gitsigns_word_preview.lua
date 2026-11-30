local M = {}
local api = vim.api
local split_words = require("devtools.diff.splitter").split_code_into_words

local function split_words_utf8(text)
    local tokens, start = {}, 1
    while true do
        local first, last = text:find("[\194-\244][\128-\191]*", start)
        if not first then
            vim.list_extend(tokens, split_words(text:sub(start)))
            return tokens
        end
        vim.list_extend(tokens, split_words(text:sub(start, first - 1)))
        table.insert(tokens, text:sub(first, last))
        start = last + 1
    end
end

local function hunk_at_cursor(buf)
    local line = api.nvim_win_get_cursor(0)[1]
    local hunks = require("gitsigns.hunks")
    local line_count = api.nvim_buf_line_count(buf)
    local view = require("gitsigns.unified").get_view()
    if view then
        return hunks.find_hunk(line, view.hunks, line_count)
    end

    local entry = require("gitsigns.cache").cache[buf]
    if entry then
        local hunk = require("gitsigns.async").run(function()
            local unstaged = entry:get_hunks(true, false) or {}
            return entry:get_cursor_hunk(unstaged)
                or entry:get_cursor_hunk(hunks.filter_common(entry:get_hunks(true, true) or {}, unstaged) or {})
        end):wait()
        if hunk then
            return hunk
        end
    end
    return hunks.find_hunk(line, require("clanker_pair").review_hunks(buf), line_count)
end

local function popup_lines(hunk)
    local old = table.concat(hunk.removed.lines, "\n"):gsub("\r\n", "\n"):gsub("\r$", "")
    local new = table.concat(hunk.added.lines, "\n"):gsub("\r\n", "\n"):gsub("\r$", "")
    local diff
    if #old * #new <= 4000000 and #old + #new <= 32000 then
        diff = require("devtools.diff.combined").combined_diff(old, new, split_words_utf8)
    else
        diff = { { "-", old .. "\n" }, { "+", new .. "\n" } }
    end
    local colors = { ["+"] = "WordPreviewAdd", ["-"] = "WordPreviewDelete", ["="] = "NormalFloat" }
    local line, lines = {}, {}
    for _, chunk in ipairs(diff) do
        local parts = vim.split(chunk[2], "\n", { plain = true })
        for i, part in ipairs(parts) do
            if i > 1 then
                table.insert(lines, #line > 0 and line or { { "", "NormalFloat" } })
                line = {}
            end
            if part ~= "" then
                table.insert(line, { part, colors[chunk[1]] })
            end
        end
    end
    if #line > 0 then
        table.insert(lines, line)
    end
    return lines
end

function M.open()
    local popup = require("gitsigns.popup")
    if popup.focus_open("hunk") then
        return
    end
    local hunk = hunk_at_cursor(api.nvim_get_current_buf())
    if not hunk then
        return
    end
    local lines = popup_lines(hunk)
    if #lines == 0 then
        return
    end

    local dark = vim.o.background == "dark"
    api.nvim_set_hl(0, "WordPreviewAdd", { fg = dark and "#b5ebc1" or "#1d512a", bg = dark and "#203e2b" or "#d8efdc", default = true })
    api.nvim_set_hl(0, "WordPreviewDelete", { fg = dark and "#ffc0c0" or "#782828", bg = dark and "#542c2c" or "#f6dcdc", default = true })
    local opts = vim.deepcopy(require("gitsigns.config").config.preview_config)
    local max_width = math.max(1, vim.o.columns - 4)
    local max_height = math.max(1, vim.o.lines - vim.o.cmdheight - 2)
    for _, line in ipairs(lines) do
        local text = vim.iter(line):map(function(chunk) return chunk[1] end):join("")
        if vim.fn.strdisplaywidth(text) >= max_width then
            opts.width = opts.width or max_width
            break
        end
    end
    if #lines > max_height then
        opts.height = opts.height or max_height
    end
    popup.create(lines, opts, "hunk")
end

return M
