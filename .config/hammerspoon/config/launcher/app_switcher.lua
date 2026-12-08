local M = {}
local tap, watcher, panel
local apps, selected
local lastActivated = {}
local eventTypes = hs.eventtap.event.types
local keycodes = hs.keycodes.map

local function dismiss()
    if panel then panel:delete(); panel = nil end
    apps, selected = nil, nil
end

local function runningApps(frontmost)
    local candidates = {}
    for _, app in ipairs(hs.application.runningApplications()) do
        if app:kind() == 1 and app:bundleID() ~= 'com.apple.finder' then
            table.insert(candidates, app)
        end
    end
    table.sort(candidates, function(a, b)
        local aPID, bPID = a:pid(), b:pid()
        if aPID == frontmost then return bPID ~= frontmost end
        if bPID == frontmost then return false end
        local aTime, bTime = lastActivated[aPID] or 0, lastActivated[bPID] or 0
        if aTime ~= bTime then return aTime > bTime end
        return aPID < bPID
    end)
    return candidates
end

local function draw()
    local screen = hs.screen.mainScreen():frame()
    local width, rowHeight, padding = math.min(340, screen.w), 38, 8
    local rows = math.min(#apps, math.max(1, math.floor((screen.h - 2 * padding) / rowHeight)))
    local height = rows * rowHeight + 2 * padding
    local first = math.min(math.max(1, selected - math.floor(rows / 2)), #apps - rows + 1)
    local elements = {{
        type = 'rectangle', roundedRectRadii = {xRadius = 12, yRadius = 12},
        fillColor = {white = 0.12, alpha = 0.97}, action = 'fill',
    }}
    for index = first, first + rows - 1 do
        local app = apps[index]
        local y = padding + (index - first) * rowHeight
        if index == selected then
            table.insert(elements, {
                type = 'rectangle', roundedRectRadii = {xRadius = 7, yRadius = 7},
                frame = {x = padding, y = y, w = width - 2 * padding, h = rowHeight},
                fillColor = {red = 0.17, green = 0.38, blue = 0.70}, action = 'fill',
            })
        end
        local bundleID = app:bundleID()
        local icon = bundleID and hs.image.imageFromAppBundle(bundleID)
        if icon then
            table.insert(elements, {
                type = 'image', image = icon,
                frame = {x = 16, y = y + 6, w = 26, h = 26},
            })
        end
        table.insert(elements, {
            type = 'text', text = app:name() or bundleID or tostring(app:pid()),
            textColor = {white = 1}, textSize = 15, textLineBreak = 'truncateTail',
            frame = {x = 52, y = y + 9, w = width - 68, h = 24},
        })
    end

    if not panel then
        panel = hs.canvas.new({
            x = screen.x + (screen.w - width) / 2, y = screen.y + (screen.h - height) / 2,
            w = width, h = height,
        })
        panel:level('overlay')
        panel:behaviorAsLabels({'canJoinAllSpaces', 'fullScreenAuxiliary'})
    end
    panel:replaceElements(elements):show()
end

local function cycle(backwards)
    if not apps then
        local front = hs.application.frontmostApplication()
        local frontmost = front and front:pid()
        apps = runningApps(frontmost)
        if #apps == 0 then dismiss(); return end
        selected = apps[1]:pid() == frontmost and 1 or (backwards and 1 or 0)
    end
    selected = (selected - 1 + (backwards and -1 or 1)) % #apps + 1
    draw()
end

local function handleEvent(event)
    local flags = event:getFlags()
    local kind = event:getType()
    if kind == eventTypes.flagsChanged then
        if apps and not flags.cmd then
            local app = apps[selected]
            dismiss()
            app:activate()
        end
        return false
    end
    local key = event:getKeyCode()
    if key == keycodes.tab and flags.cmd and not flags.alt and not flags.ctrl then
        cycle(flags.shift)
        return true
    end
    if apps and key == keycodes.escape then
        dismiss()
        return true
    end
    return false
end

function M.init()
    if tap then return end
    watcher = hs.application.watcher.new(function(_, event, app)
        if not app then return end
        if event == hs.application.watcher.activated then
            lastActivated[app:pid()] = hs.timer.absoluteTime()
        elseif event == hs.application.watcher.terminated then
            lastActivated[app:pid()] = nil
        end
    end):start()
    tap = hs.eventtap.new({eventTypes.keyDown, eventTypes.flagsChanged}, handleEvent):start()
end

return M
