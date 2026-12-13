-- Run from .config/hammerspoon with lua config/macros/obs_test.lua
local running, canStart = true, true
local launches, checks, alerts = 0, 0, {}
local finish
local mock = {
    application = {
        applicationsForBundleID = function() return running and { {} } or {} end,
        launchOrFocusByBundleID = function(id)
            assert(id == "com.obsproject.obs-studio")
            launches = launches + 1
            return true
        end,
    },
    alert = { show = function(message) table.insert(alerts, message) end },
    task = { new = function(path, callback, args)
        assert(path == os.getenv("HOME") .. "/.local/bin/check_camlink")
        assert(#args == 1 and args[1] == "--fix")
        checks = checks + 1
        finish = callback
        return { start = function() return canStart end }
    end },
}
local log = { info = function() end, error = function() end }
local env = setmetatable({
    hs = mock,
    require = function() return { hammerspoons = function() return log end } end,
}, { __index = _G })
assert(loadfile("config/macros/obs.lua", "t", env))()
local open = env.StreamDeckOpenOBS

assert(open() and launches == 1 and checks == 0)
running = false
assert(open() and open() and checks == 1 and launches == 1)
finish(0, "Updated 3 source(s). Reopen OBS to verify the picture.", "")
assert(launches == 2 and alerts[1]:find("3 sources updated"))
assert(open())
finish(1, "FAIL  camlink  ·  Use Buffering ON", "")
assert(launches == 3 and alerts[2]:find("Use Buffering ON"))
canStart = false
assert(open() and launches == 4 and alerts[3]:find("unavailable"))
canStart = true
assert(open())
finish(0, "No Cam Link port changes to apply.", "")
assert(launches == 5 and #alerts == 3)
