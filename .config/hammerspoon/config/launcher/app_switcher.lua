-- Cmd+Tab style app switcher.
--
-- Hold Cmd and tap Tab / Shift+Tab to cycle running apps; releasing Cmd
-- activates the highlighted app. Escape dismisses without switching. While
-- the panel is open:
--   * typing letters jumps to the first app (in current list order) whose
--     name starts with the typed prefix (buffer resets after a short pause)
--   * the arrow keys cycle like Tab does

local M = {}

local log = hs.logger.new("app_switcher")

-- Experiment: when the cursor is on a different screen than the one the
-- switcher is drawn on, log a warning and show a red bar across the bottom
-- of the list naming the cursor's screen. Set to false to silence both.
local show_screen_mismatch_warning = true

local tap, watcher, panel
local apps, selected
local last_activated = {}
local icon_cache = {}
local query_buffer = ""
local query_timer
local screen_mismatch_logged = false
local event_types = hs.eventtap.event.types
local keycodes = hs.keycodes.map

local row_height = 44
local padding = 8
local query_idle_timeout = 0.8

local function dismiss()
    if panel then panel:delete(); panel = nil end
    apps, selected = nil, nil
    icon_cache = {} -- pick up icon changes without restarting Hammerspoon
    query_buffer = ""
    screen_mismatch_logged = false
    if query_timer then query_timer:stop(); query_timer = nil end
end

local function running_apps(frontmost)
    local candidates = {}
    for _, app in ipairs(hs.application.runningApplications()) do
        if app:kind() == 1 and app:bundleID() ~= "com.apple.finder" then
            table.insert(candidates, app)
        end
    end
    table.sort(candidates, function(a, b)
        local a_pid, b_pid = a:pid(), b:pid()
        if a_pid == frontmost then return b_pid ~= frontmost end
        if b_pid == frontmost then return false end
        local a_time, b_time = last_activated[a_pid] or 0, last_activated[b_pid] or 0
        if a_time ~= b_time then return a_time > b_time end
        return a_pid < b_pid
    end)
    return candidates
end

local function icon_for(app)
    local bundle_id = app:bundleID()
    if not bundle_id then return nil end
    if icon_cache[bundle_id] == nil then
        icon_cache[bundle_id] = hs.image.imageFromAppBundle(bundle_id)
    end
    return icon_cache[bundle_id]
end

-- Frontmost (highest z-order) window title per pid, so each row can show
-- the app name plus its current window title, macOS Sonoma style.
local function window_titles_by_pid()
    local titles = {}
    for _, win in ipairs(hs.window.orderedWindows()) do
        local pid = win:pid()
        if pid and titles[pid] == nil then
            titles[pid] = win:title()
        end
    end
    return titles
end

local function draw()
    local main_screen = hs.screen.mainScreen()
    local screen = main_screen:frame()
    local width = math.min(360, screen.w)
    local titles = window_titles_by_pid()

    local cursor_screen = hs.mouse.getCurrentScreen()
    local screen_mismatch = show_screen_mismatch_warning
        and cursor_screen ~= nil
        and cursor_screen:id() ~= main_screen:id()
    if screen_mismatch and not screen_mismatch_logged then
        log:w("switcher is drawn on the main screen '%s' but the cursor is on '%s'",
            main_screen:name(), cursor_screen:name())
        screen_mismatch_logged = true
    end
    local warning_height = screen_mismatch and 22 or 0

    local rows = math.min(#apps,
        math.max(1, math.floor((screen.h - 2 * padding - warning_height) / row_height)))
    local height = rows * row_height + 2 * padding + warning_height
    local first = math.min(math.max(1, selected - math.floor(rows / 2)), #apps - rows + 1)
    local elements = {{
        type = "rectangle", roundedRectRadii = {xRadius = 12, yRadius = 12},
        fillColor = {white = 0.12, alpha = 0.97}, action = "fill",
    }}
    for index = first, first + rows - 1 do
        local app = apps[index]
        local y = padding + (index - first) * row_height
        if index == selected then
            table.insert(elements, {
                type = "rectangle", roundedRectRadii = {xRadius = 7, yRadius = 7},
                frame = {x = padding, y = y, w = width - 2 * padding, h = row_height},
                fillColor = {red = 0.17, green = 0.38, blue = 0.70}, action = "fill",
            })
        end
        local icon = icon_for(app)
        if icon then
            table.insert(elements, {
                type = "image", image = icon,
                frame = {x = 16, y = y + 8, w = 28, h = 28},
            })
        end
        table.insert(elements, {
            type = "text", text = app:name() or app:bundleID() or tostring(app:pid()),
            textColor = {white = 1}, textSize = 14, textLineBreak = "truncateTail",
            frame = {x = 54, y = y + 5, w = width - 70, h = 18},
        })
        local title = titles[app:pid()]
        if title and title ~= "" then
            table.insert(elements, {
                type = "text", text = title,
                textColor = {white = 0.65}, textSize = 11, textLineBreak = "truncateTail",
                frame = {x = 54, y = y + 23, w = width - 70, h = 15},
            })
        end
    end
    if screen_mismatch then
        local bar_y = height - padding - 14
        table.insert(elements, {
            type = "rectangle", roundedRectRadii = {xRadius = 4, yRadius = 4},
            frame = {x = padding, y = bar_y, w = width - 2 * padding, h = 14},
            fillColor = {red = 0.85, green = 0.15, blue = 0.15, alpha = 0.95},
            action = "fill",
        })
        table.insert(elements, {
            type = "text",
            text = ("cursor on '%s' — panel on main screen"):format(cursor_screen:name()),
            textColor = {white = 1}, textSize = 10, textLineBreak = "truncateTail",
            alignment = "center",
            frame = {x = padding, y = bar_y, w = width - 2 * padding, h = 14},
        })
    end

    if not panel then
        panel = hs.canvas.new({
            x = screen.x + (screen.w - width) / 2, y = screen.y + (screen.h - height) / 2,
            w = width, h = height,
        })
        panel:level("overlay")
        panel:behaviorAsLabels({"canJoinAllSpaces", "fullScreenAuxiliary"})
    end
    panel:replaceElements(elements):show()
end

local function select_by_query_prefix()
    if query_buffer == "" then return end
    local needle = query_buffer:lower()
    for index, app in ipairs(apps) do
        local name = (app:name() or ""):lower()
        if name:sub(1, #needle) == needle then
            selected = index
            break
        end
    end
end

local function cycle(backwards)
    if not apps then
        local front = hs.application.frontmostApplication()
        local frontmost = front and front:pid()
        apps = running_apps(frontmost)
        if #apps == 0 then dismiss(); return end
        -- The frontmost app is normally first in the recency-sorted list.
        -- When it is missing (e.g. Finder is excluded from the list), forward
        -- starts at the most recently used app and backward starts at the
        -- least recently used app.
        local frontmost_is_first = apps[1]:pid() == frontmost
        if frontmost_is_first then
            selected = 1
        elseif backwards then
            selected = #apps + 1 -- the -1 step below wraps to the last app
        else
            selected = 0 -- the +1 step below wraps to the first app
        end
    end
    selected = (selected - 1 + (backwards and -1 or 1)) % #apps + 1
    query_buffer = "" -- explicit cycling starts a fresh type-ahead query
    draw()
end

local function handle_event(event)
    local flags = event:getFlags()
    local kind = event:getType()
    if kind == event_types.flagsChanged then
        if apps and not flags.cmd then
            local app = apps[selected]
            dismiss()
            -- The app may have terminated while the panel was open.
            if app and app:isRunning() then app:activate() end
        end
        return false
    end
    local key = event:getKeyCode()
    if key == keycodes.tab and flags.cmd and not flags.alt and not flags.ctrl then
        cycle(flags.shift)
        return true
    end
    if not apps then return false end
    if key == keycodes.escape then
        dismiss()
        return true
    end
    if key == keycodes.up then
        cycle(true)
        return true
    end
    if key == keycodes.down then
        cycle(false)
        return true
    end
    local character = event:getCharacters()
    if character then character = character:sub(1, 1):lower() end
    if character and character:match("^[%a%d]$") then
        query_buffer = query_buffer .. character
        if query_timer then query_timer:stop() end
        query_timer = hs.timer.doAfter(query_idle_timeout, function()
            query_buffer = ""
            query_timer = nil
        end)
        select_by_query_prefix()
        draw()
        return true
    end
    return false
end

function M.init()
    if tap then return end
    watcher = hs.application.watcher.new(function(_, event, app)
        if not app then return end
        local pid = app:pid()
        if event == hs.application.watcher.activated then
            last_activated[pid] = hs.timer.absoluteTime()
        elseif event == hs.application.watcher.launched then
            -- Seed recency on launch so a new app does not sort as
            -- "never activated" until its first activation event.
            last_activated[pid] = hs.timer.absoluteTime()
        elseif event == hs.application.watcher.terminated then
            last_activated[pid] = nil
        end
    end):start()
    tap = hs.eventtap.new({event_types.keyDown, event_types.flagsChanged}, handle_event):start()
end

return M
