-- Native chooser dimensions in screen points, including the search field.
local M = {}

function M.frames(screen)
    local rows = math.max(3, math.min(10, math.floor((screen.h * 0.50 - 94) / 42)))
    local w = math.floor(screen.w * 0.60)
    local h = 94 + 42 * rows
    local x, y = screen.x + math.floor((screen.w - w) / 2), screen.y + screen.h - h - 8
    return {x=x, y=y, w=w, h=h}, {x=x, y=screen.y+10, w=w, h=y-screen.y-18}, rows
end

return M
