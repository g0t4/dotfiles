local tasks, timers, results = {}, {}, {}
hs = {
    fs = {attributes = function() return true end, temporaryDirectory = function() return "/tmp/" end},
    host = {uuid = function() return "voice-test-" .. #tasks end},
    audiodevice = {defaultInputDevice = function() return {name = function() return "Mic" end} end},
    alert = {show = function() return 1 end, closeSpecific = function() end},
    timer = {doAfter = function(_, fn)
        table.insert(timers, fn)
        return {stop = function() end}
    end},
    task = {new = function(path, callback, args)
        local task = {callback = callback, args = args, path = path,
            start = function() return true end, isRunning = function() return true end,
            terminate = function(self) self.cancelled = true end,
            interrupt = function(self) self.stopped = true end}
        table.insert(tasks, task)
        return task
    end},
}
local voice = dofile(".config/hammerspoon/config/launcher/voice.lua")
local function apply(text) table.insert(results, text) end
local remove = os.remove
local removed = {}
os.remove = function(path) removed[path] = true end
voice.toggle(apply)
voice.toggle(apply)
assert(tasks[1].stopped and voice.busy())
tasks[1].callback(255)
assert(tasks[2].path:match("whisper%-cli$"))
tasks[2].callback(0, " Network  Watch.\n")
assert(results[1] == "Network Watch" and not voice.busy())
assert(removed[tasks[1].args[#tasks[1].args]])
voice.toggle(apply)
voice.cancel()
voice.toggle(apply)
tasks[3].callback(0)
assert(#tasks == 4 and tasks[3].cancelled and voice.busy())
tasks[4].callback(0)
voice.cancel()
tasks[5].callback(0, "stale")
assert(#results == 1 and tasks[5].cancelled)
voice.toggle(apply)
timers[#timers]()
assert(not voice.busy() and tasks[6].cancelled)
assert(voice.clean(" [BLANK_AUDIO] ") == "")
os.remove = remove
print("Voice input, stop, cleanup, cancellation and timeout passed")
