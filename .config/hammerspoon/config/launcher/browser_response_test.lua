-- Run from the dotfiles root with lua .config/hammerspoon/config/launcher/browser_response_test.lua
local response = dofile(".config/hammerspoon/config/launcher/browser_response.lua")
local toolbar = {}
local trigger, button, enabled, opened
function toolbar:displayMode() return self end
function toolbar:modifyItem(item) enabled = item.enable end
local path = os.tmpname()
os.remove(path)
hs = {
    webview = {toolbar = {new = function(_, items)
        button = items[1].fn
        return toolbar
    end}},
    hotkey = {bind = function(_, key, fn)
        assert(key == "o")
        trigger = fn
        return {delete = function() trigger = nil end}
    end},
    fs = {temporaryDirectory = function() return "/tmp" end},
    host = {uuid = function() return path:match("[^/]+$") end},
    urlevent = {
        getDefaultHandler = function() return "browser" end,
        openURLWithBundle = function(url, bundle)
            assert(bundle == "browser")
            local file = assert(io.open(url:sub(8)))
            opened = file:read("a")
            file:close()
            os.remove(url:sub(8))
            return true
        end,
    },
}
response.attach({attachedToolbar = function(_, t) assert(t == toolbar) end})
response.ready("<svg/>")
assert(enabled and trigger == button)
trigger()
assert(opened == "<svg/>")
response.reset()
assert(not enabled and not trigger)
opened = nil
button()
assert(not opened)
response.ready("new response")
button()
assert(opened == "new response")
