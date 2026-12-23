local M = {}
local view, timer, last

local function escape(value)
    return (tostring(value):gsub("&", "&amp;"):gsub("<", "&lt;"):gsub(">", "&gt;"))
end

function M.html(hit, rank)
    local pos = hit.start and string.format("%g–%g s", hit.start, hit["end"])
        or (hit.line and ("Lines " .. hit.line .. "–" .. hit.end_line)) or "Whole image"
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

function M.close()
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
    end
    update()
    if view then
        view:show()
        timer = hs.timer.doEvery(0.08, update)
    end
    return true
end

return M
