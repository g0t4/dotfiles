local M = {}
local view, timer, last

local function escape(value)
    return (tostring(value):gsub("&", "&amp;"):gsub("<", "&lt;"):gsub(">", "&gt;"))
end

function M.html(hit, rank)
    local pos = hit.start and string.format("%g–%g s", hit.start, hit["end"])
        or (hit.line and ("Lines " .. hit.line .. "–" .. hit.end_line)) or "Whole image"
    if hit.part then pos = string.format("Line %d · Part %d/%d", hit.line, hit.part, hit.parts) end
    local keys = {}
    for key in pairs(hit) do
        if key ~= "text" then keys[#keys+1] = key end
    end
    table.sort(keys)
    local rows = {}
    for _, key in ipairs(keys) do
        rows[#rows+1] = "<dt>" .. escape(key) .. "</dt><dd>" .. escape(hit[key]) .. "</dd>"
    end
    return [[<!doctype html><meta charset="utf-8"><style>
    body{background:#141921;color:#f4f6fb;margin:20px;font:14px -apple-system;overflow-wrap:anywhere}
    header{color:#81dfc2;letter-spacing:1px;font-size:11px;font-weight:700}
    h2{font-size:17px;line-height:1.35;margin:12px 0}
    b{color:#f7cb83}dl{font:12px/1.45 Menlo}dt{color:#91b5ff;padding-top:7px}
    dd{margin:2px 0;border-bottom:1px solid #303946;padding-bottom:7px}
    footer{float:right;color:#abb6c8;letter-spacing:0}
    </style><header><footer>⌥← Close</footer>SLOP GREP · #]] .. escape(rank)
        .. "</header><h2>" .. escape(hit.path:match("[^/]+$") or hit.path)
        .. "</h2><b>" .. escape(pos) .. " · " .. escape(hit.model)
        .. string.format(" · %.4f", hit.score) .. "</b><dl>" .. table.concat(rows) .. "</dl>"
end

local code, highlighter
local python = os.getenv("HOME") .. "/repos/github/g0t4/dotfiles/.venv/bin/python"

function M.source(hit, text, highlighted)
    local first = tonumber(hit.line) or 1
    local title = "INDEXED SOURCE"
    if hit.part then
        first = 1
        title = string.format("JSONL · LINE %d · PART %d/%d", hit.line, hit.part, hit.parts)
    end
    local lines = {}
    local background = highlighted and highlighted.background or "#141921"
    local foreground = highlighted and highlighted.text or "#e3eaf1"
    local body = (highlighted and highlighted.html or escape(text)):gsub("\n$", "")
    for line in (body .. "\n"):gmatch("(.-)\n") do
        lines[#lines+1] = '<div><i>' .. (first+#lines) .. '</i><span>' .. line .. '</span></div>'
    end
    return [[<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><style>
    body{margin:0;background:]] .. background .. [[;color:]] .. foreground .. [[;font:14px/1.5 Menlo,monospace}
    header{position:sticky;top:0;padding:12px 18px;background:#1d2631;color:#bed0e7;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px}
    b{color:#81dfc2;margin-right:15px;letter-spacing:1px}
    main{padding:12px 16px 20px 0}main div{display:flex}main div:hover{background:#233145}
    i{color:#8395ae;text-align:right;flex:0 0 5em;margin-right:18px;user-select:none;font-style:normal}
    div>span{white-space:pre-wrap;tab-size:4;overflow-wrap:anywhere;min-width:0}
    </style><header><b>]] .. title .. [[</b>]] .. escape(hit.path) .. '</header><main>' .. table.concat(lines) .. '</main>'
end

local function clearCode()
    local old = highlighter
    highlighter = nil
    if old then old:terminate() end
    if code then code:delete(); code = nil end
end

local function preview(row, screen)
    if not row.grepCode or row.grepCode == "" then clearCode(); return end
    local hit, text = row.grepHit, row.grepCode
    if not code then
        local _, frame = require("config.launcher.layout").frames(screen)
        code = hs.webview.new(frame)
        code:windowStyle(hs.webview.windowMasks.nonactivating)
        code:level(hs.drawing.windowLevels.floating)
    end
    if highlighter then highlighter:terminate(); highlighter = nil end
    code:html(M.source(hit, text))
    code:show()
    if not hs.fs.attributes(python) then return end
    local task
    task = hs.task.new(python, function(status, out)
        if task ~= highlighter then return end
        highlighter = nil
        if not code or status ~= 0 then return end
        local ok, result = pcall(hs.json.decode, out)
        if ok and type(result) == "table" and type(result.html) == "string" then
            code:html(M.source(hit, text, result))
        end
    end, {"-I", "-m", "wes.syntax.web", hit.part and "record.json" or hit.path})
    if task then
        highlighter = task
        task:setInput(text)
        if not task:start() then highlighter = nil end
    end
end

function M.close()
    clearCode()
    if timer then timer:stop(); timer = nil end
    if view then view:delete(); view = nil end
    last = nil
end

function M.toggle(chooser, right)
    if right then return M.open(chooser) end
    if not view then return false end
    M.close()
    return true
end

function M.open(chooser)
    if view then return true end
    if not chooser:isVisible() then return false end
    local choice = chooser:selectedRowContents()
    if not choice or not choice.grepHit then return false end
    local screen = hs.screen.mainScreen():frame()
    local width = math.min(440, math.floor(screen.w * 0.2) - 16)
    view = hs.webview.new({x=screen.x+screen.w-width-8, y=screen.y+32, w=width, h=screen.h-64})
    view:windowStyle(hs.webview.windowMasks.nonactivating)
    view:level(hs.drawing.windowLevels.floating)
    local function update()
        if not chooser:isVisible() then M.close(); return end
        local rank = chooser:selectedRow()
        if rank == last then return end
        local row = chooser:selectedRowContents()
        if not row or not row.grepHit then M.close(); return end
        last = rank
        view:html(M.html(row.grepHit, rank))
        preview(row, screen)
    end
    update()
    if view then
        view:show()
        timer = hs.timer.doEvery(0.08, update)
    end
    return true
end

return M
