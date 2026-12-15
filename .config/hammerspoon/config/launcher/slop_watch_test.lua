-- Run from dotfiles root with lua .config/hammerspoon/config/launcher/slop_watch_test.lua
local picker, started, revealed
local item = {path = "/tmp/a ' log.log", log = true, identity = "1:23"}
local status = {at = os.time(), checks = {files = {
    alerts = {one = "big log"}, details = {files = {one = item}},
}}}
local original = io.open
io.open = function() return {read = function() return "" end, close = function() end} end
hs = {
    json = {decode = function() return status end},
    chooser = {new = function(callback)
        picker = {
            choose = callback,
            choices = function(self, rows) self.rows = rows; return self end,
            show = function() end,
        }
        return picker
    end},
    task = {new = function(_, _, args)
        return {start = function() started = args; return true end}
    end},
}
package.loaded["config.launcher.pip_rot"] = {reveal = function(paths) revealed = paths[1] end}
local watch = dofile(".config/hammerspoon/config/launcher/slop_watch.lua")
local function selectRow(index) picker.choose(picker.rows[index]) end
watch.show()
selectRow(1)
selectRow(1)
assert(revealed == item.path)
for i, action in ipairs({"roll", "trash"}) do
    started = nil
    watch.show()
    selectRow(1)
    selectRow(i+1)
    assert(not started)
    selectRow(1)
    assert(not started)
    watch.show()
    selectRow(1)
    selectRow(i+1)
    selectRow(2)
    assert(started[1] == action and started[2] == item.path and started[3] == item.identity)
end
io.open = original
print("Slop Watch reveal, cancel, confirmation and log arguments passed")
