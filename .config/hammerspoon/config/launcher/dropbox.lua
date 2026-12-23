-- Finder's Dropbox extension attaches the menu to the list, not to the filename.
local M = {}
local pending
local title = "Make available offline"

function M.targets(context)
    if not context or not (context.source == "finder" or
        (context.source == "pip-rot" and context.selection_explicit)) then return end
    local root = hs.fs.pathToAbsolute(os.getenv("HOME") .. "/wesdropbox")
    if not root then return end
    local paths, parent = {}, nil
    for i, raw in ipairs(context.paths) do
        local path = hs.fs.pathToAbsolute(raw)
        if not path or path:sub(1, #root + 1) ~= root .. "/" then return end
        local dir = path:match("^(.+)/")
        if parent and parent ~= dir then return end
        paths[i], parent = path, dir
    end
    if #paths > 0 then return paths end
end

local function selectedField(outline, paths)
    local rows = outline.AXSelectedRows or {}
    if #rows ~= #paths then return end
    local wanted, first = {}, nil
    for _, path in ipairs(paths) do wanted[path] = true end
    for _, row in ipairs(rows) do
        local cell = row:cell(1)
        local field = cell and cell:textField(1)
        local path = field and (field.AXURL or {}).filePath
        if not path or not wanted[path:gsub("/$", "")] then return end
        wanted[path:gsub("/$", "")] = nil
        first = first or field
    end
    return first
end

function M.offline(paths)
    if pending then return hs.alert.show("Dropbox action in progress") end
    local origin = hs.application.frontmostApplication()
    local finder = hs.application.get("com.apple.finder")
    local ax = hs.axuielement.applicationElement(finder)
    local outline, pressed
    local function finish(message)
        if pending then pending:stop() end
        pending = nil
        if outline then
            local menu = outline:menu(1)
            if menu then menu:performAction("AXCancel") end
        end
        if finder:isFrontmost() and origin and origin ~= finder then origin:activate() end
        hs.alert.show(message)
    end
    local function watch()
        local tries = 0
        pending = hs.timer.doEvery(0.05, function()
            tries = tries + 1
            if pressed then
                -- Let Finder dispatch the plugin command before returning focus to Pip Rot.
                if not outline:menu(1) then
                    outline = nil
                    return finish("Dropbox offline request sent (" .. #paths .. ")")
                end
                if tries > 80 then finish("Check Dropbox status in Finder") end
                return
            end
            if tries > 40 then
                return finish(outline and "Already offline or Dropbox action unavailable" or "Check Finder selection and use List view")
            end
            if not finder:isFrontmost() then
                if outline then finish("Dropbox action cancelled") end
                return
            end
            if not outline then
                local view = ax.AXFocusedUIElement
                if not view or view.AXRole ~= "AXOutline" or view:menu(1) then return end
                local field = selectedField(view, paths)
                if not field then return end
                outline = view
                -- Finder can hold this call until the menu closes. Poll for the menu separately.
                field:setTimeout(0.05)
                field:performAction("AXShowMenu")
                return
            end
            local menu = outline:menu(1)
            local item = menu and menu:menuItem_by_title(title)
            if not item or not item.AXEnabled then return end
            if not selectedField(outline, paths) then return finish("Selection changed") end
            if not item:performAction("AXPress") then return finish("Dropbox action failed") end
            pressed = true
        end)
    end
    local args = {"-e", [[on run paths
        set itemsToShow to {}
        repeat with p in paths
            set end of itemsToShow to POSIX file (contents of p) as alias
        end repeat
        tell application "Finder"
            reveal itemsToShow
            if (count itemsToShow) > 1 then set selection to itemsToShow
            activate
        end tell
    end run]], table.unpack(paths)}
    pending = hs.task.new("/usr/bin/osascript", function(code)
        pending = nil
        if code == 0 then watch() else finish("Could not reveal Dropbox selection") end
    end, args)
    if not pending or not pending:start() then pending = nil; finish("Could not start Finder helper") end
end

return M
