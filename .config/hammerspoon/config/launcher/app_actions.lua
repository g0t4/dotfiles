-- App-specific lifecycle handlers; no generic kill/relaunch fallback.
local M = {}
local log = require("config.logs").hammerspoons()
local powerpointBundleID = "com.microsoft.Powerpoint"
local reelID = "com.g0t4.slop-reel"
local pendingRestarts = {}

local function canRestart(context)
    if not context or (context.source ~= "pip-rot" and context.source ~= "powerpoint" and context.source ~= "slop-reel") then return false end
    for _, capability in ipairs(context.capabilities or {}) do
        if capability == "restart" then return true end
    end
    return false
end

function M.choices(context)
    if not canRestart(context) then return {} end
    local description = context.source == "powerpoint"
        and "PowerPoint · quit and relaunch; reopen your presentation afterward"
        or (context.source == "slop-reel" and "Slop Reel · restore video playlists and playheads"
        or "Pip Rot · restore tabs and current directory")
    local choices = {{text = "Restart App", subText = description,
        action = "restart_app", app_context = context,
        image = hs.image.imageFromName("NSRefreshTemplate")}}
    if context.source == "slop-reel" then
        -- The picker prepends each choice. Keep Restart first as before.
        local app = hs.application.applicationForPID(context.pid)
        if app and app:bundleID() == reelID then
            table.insert(choices, 1, {text = "Close Other Instances of Slop Reel",
                subText = "Keep this instance and all its windows · quit other copies",
                action = "close_other_reels", app_context = context,
                image = hs.image.imageFromName("NSStopProgressTemplate")})
        end
    end
    if context.source == "pip-rot" then
        local folders = false
        for _, capability in ipairs(context.capabilities or {}) do
            if capability == "folder-actions" then folders = true end
        end
        if folders then
            local function add(text, command, detail)
                table.insert(choices, {text = text, subText = detail, action = "pip_rot_folder",
                    command = command, app_context = context, image = hs.image.imageFromName("NSFolder")})
            end
            add("New Folder Inside", "new-folder-inside", "Create inside the selected folder, or file's parent; rename inline")
            add("New Path…", "new-path", "Trailing / creates directories; otherwise a file, with parents")
            add("Edit Directory Notes", "edit-directory-notes", "Edit .rotten.md in place; create notes if absent")
            local parent
            local siblings = context.selection_explicit == true and #(context.paths or {}) > 0
            for _, path in ipairs(context.paths or {}) do
                local directory = path:match("^(.*)/[^/]+$")
                if parent and parent ~= directory then siblings = false end
                parent = directory
            end
            if siblings then
                add("New Folder with Selection", "new-folder-with-selection", "Move selected siblings into a new folder; rename inline")
            end
        end
    end
    return choices
end

local function requestAction(directory, context, command, appName)
    local filename = directory .. "request-" .. context.pid .. ".json"
    local temporary = filename .. ".tmp"
    local file, err = io.open(temporary, "w")
    if file then
        file:write(hs.json.encode({version = 1, pid = context.pid, command = command}))
        file:close()
        local ok
        ok, err = os.rename(temporary, filename)
        if ok then
            log:info("Requested app action:", command, "for", context.source, context.pid)
            return true
        end
        os.remove(temporary)
    end
    log:error("Could not request app action:", command, "error:", err)
    hs.alert.show("Could not request " .. appName .. " " .. command)
    return false
end

function M.closeOtherReelsFromFocus()
    local app = hs.application.frontmostApplication()
    if not app or app:bundleID() ~= reelID then return false end
    return M.closeOtherReels({source = "slop-reel", pid = app:pid()})
end

function M.closeOtherReels(context)
    if not context or context.source ~= "slop-reel" then return false end
    -- Focus may have moved to the chooser. Keep the process that opened it.
    local keep = hs.application.applicationForPID(context.pid)
    if not keep or keep:bundleID() ~= reelID then
        hs.alert.show("Original Slop Reel instance is no longer available")
        return false
    end
    local count = 0
    for _, app in ipairs(hs.application.applicationsForBundleID(reelID)) do
        if app:pid() ~= context.pid and app:bundleID() == reelID then
            local directory = os.getenv("HOME") .. "/.local/state/slop-reel/"
            local live = hs.json.read(directory .. "context-" .. app:pid() .. ".json")
            local cooperative = false
            if live and live.source == "slop-reel" and live.pid == app:pid() then
                for _, capability in ipairs(live.capabilities or {}) do
                    if capability == "quit" then cooperative = true end
                end
            end
            if cooperative then
                requestAction(directory, live, "quit", "Slop Reel")
            else
                app:kill() -- Older bundles only support native quit.
            end
            count = count + 1
        end
    end
    if count == 0 then hs.alert.show("No other Slop Reel instances open") end
    return true
end

function M.folderAction(context, command)
    local allowed = { ["new-folder-inside"] = true, ["new-folder-with-selection"] = true,
        ["new-path"] = true, ["edit-directory-notes"] = true }
    if not context or context.source ~= "pip-rot" or not allowed[command] then return false end
    local directory = os.getenv("HOME") .. "/.local/state/pip-rot/"
    local live = hs.json.read(directory .. "context-" .. context.pid .. ".json")
    if not live or live.pid ~= context.pid or live.source ~= "pip-rot"
        or not hs.application.applicationForPID(context.pid) then
        hs.alert.show("Pip Rot is no longer available")
        return false
    end
    local capable = false
    for _, capability in ipairs(live.capabilities or {}) do
        if capability == "folder-actions" then capable = true end
    end
    if not capable then hs.alert.show("Restart Pip Rot to enable folder actions"); return false end
    local filename = directory .. "request-" .. context.pid .. ".json"
    local temporary = filename .. ".tmp"
    local file, err = io.open(temporary, "w")
    if file then
        file:write(hs.json.encode({version = 1, pid = context.pid, command = command,
            paths = context.paths, directory = context.directory}))
        file:close()
        local ok
        ok, err = os.rename(temporary, filename)
        if ok then return true end
        os.remove(temporary)
    end
    log:error("Could not request folder action:", err)
    hs.alert.show("Could not request Pip Rot folder action")
    return false
end

function M.restart(context)
    if not canRestart(context) then return false end
    if context.source == "powerpoint" then
        local app = hs.application.applicationForPID(context.pid)
        if not app or app:bundleID() ~= powerpointBundleID then
            hs.alert.show("PowerPoint is no longer available")
            return false
        end
        if pendingRestarts[context.pid] then return false end
        -- Graceful quit preserves PowerPoint's save/cancel prompts. Never force quit.
        -- Relaunch only after this exact process exits; document restoration comes later.
        local attempts = 0
        local timer
        timer = hs.timer.doEvery(0.2, function()
            attempts = attempts + 1
            if not hs.application.applicationForPID(context.pid) then
                timer:stop()
                pendingRestarts[context.pid] = nil
                if not hs.application.launchOrFocusByBundleID(powerpointBundleID) then
                    hs.alert.show("Could not relaunch PowerPoint")
                end
            elseif attempts >= 300 then
                timer:stop()
                pendingRestarts[context.pid] = nil
                hs.alert.show("PowerPoint restart stopped: quit was canceled or is still pending")
            end
        end)
        pendingRestarts[context.pid] = timer
        app:kill()
        return true
    end
    local appName = context.source == "slop-reel" and "Slop Reel" or "Pip Rot"
    local directory = os.getenv("HOME") .. "/.local/state/" .. (context.source == "slop-reel" and "slop-reel/" or "pip-rot/")
    local live = hs.json.read(directory .. "context-" .. context.pid .. ".json")
    if not canRestart(live) or live.source ~= context.source or live.pid ~= context.pid or not hs.application.applicationForPID(context.pid) then
        hs.alert.show(appName .. " is no longer available")
        return false
    end
    return requestAction(directory, context, "restart", appName)
end

return M
