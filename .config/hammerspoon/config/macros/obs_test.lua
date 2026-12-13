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

local restart = env.StreamDeckRestartOBS
local quits, clock, tick = 0, 0, nil
local app = {
    pid = function() return 42 end,
    kill = function() quits = quits + 1 end,
}
mock.application.applicationsForBundleID = function() return running and { app } or {} end
mock.application.applicationForPID = function(pid)
    assert(pid == 42)
    return running and app or nil
end
mock.timer = {
    secondsSinceEpoch = function() return clock end,
    doEvery = function(_, callback)
        tick = callback
        return { stop = function() tick = nil end }
    end,
}

-- Closed OBS goes directly to the checker.
assert(restart() and checks == 5 and quits == 0)
finish(0, "", "")
assert(launches == 6)

-- Both buttons share the same guard throughout quit and repair.
running = true
assert(restart() and restart() and open())
tick()
assert(quits == 1 and checks == 5 and launches == 6)
running = false
tick()
assert(not tick and checks == 6 and launches == 6)
assert(restart() and checks == 6)
finish(0, "", "")
assert(launches == 7)

-- Canceling a quit must not write the collection or force an exit.
running = true
assert(restart())
clock = 61
tick()
assert(not tick and quits == 2 and checks == 6 and launches == 7)
assert(alerts[#alerts]:find("restart stopped"))
assert(open() and launches == 8)
