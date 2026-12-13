-- Stream Deck single press: StreamDeckOpenOBS()   Double press: StreamDeckRestartOBS()
-- Install from the course NOTES directory: ln -s "$PWD/check_camlink.py" ~/.local/bin/check_camlink
local log = require("config.logs").hammerspoons()
local bundleID = "com.obsproject.obs-studio"
local checker = os.getenv("HOME") .. "/.local/bin/check_camlink"
local pending

local function warn(message)
    hs.alert.show(message, { fillColor = { red = 0.75, green = 0, blue = 0 } }, nil, 7)
end

local function openOBS()
    if hs.application.launchOrFocusByBundleID(bundleID) then return true end
    warn("Could not open OBS")
    return false
end

---Repair Cam Link port changes before launching OBS. Never restart a running session.
function StreamDeckOpenOBS()
    if pending then return true end
    if #hs.application.applicationsForBundleID(bundleID) > 0 then
        return openOBS()
    end

    pending = hs.task.new(checker, function(code, stdout, stderr)
        pending = nil
        if code ~= 0 then
            log:error("Cam Link check failed", code, stdout, stderr)
            local errors = {}
            for line in stdout:gmatch("[^\r\n]+") do
                if line:match("^FAIL") then table.insert(errors, line) end
            end
            local detail = #errors > 0 and table.concat(errors, "\n") or stderr:match("[^\r\n]+")
            warn("Check Cam Link in OBS\n" .. (detail or "See " .. log.basename))
        else
            log:info(stdout)
            local count = stdout:match("Updated (%d+) source")
            if count then hs.alert.show("Cam Link reconnected · " .. count .. " sources updated") end
        end
        openOBS()
    end, { "--fix" })
    if pending and pending:start() then return true end
    pending = nil
    log:error("Cannot start Cam Link check", checker)
    warn("Cam Link check unavailable\nCheck ~/.local/bin/check_camlink")
    return openOBS()
end

---Quit normally, wait for OBS to finish saving, then repair and reopen.
function StreamDeckRestartOBS()
    if pending then return true end
    local app = hs.application.applicationsForBundleID(bundleID)[1]
    if not app then return StreamDeckOpenOBS() end

    local pid = app:pid()
    local deadline = hs.timer.secondsSinceEpoch() + 60
    -- Keep quit confirmations interactive. Never force quit a recording.
    app:kill()
    pending = hs.timer.doEvery(0.2, function()
        local running = hs.application.applicationForPID(pid)
        if running and hs.timer.secondsSinceEpoch() < deadline then return end
        pending:stop()
        pending = nil
        if running then
            warn("OBS restart stopped. Quit was canceled or is still pending.")
            return
        end
        StreamDeckOpenOBS()
    end)
    return true
end
