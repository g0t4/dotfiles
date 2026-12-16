local sessions = dofile(".config/hammerspoon/config/launcher/sessions.lua")
assert(sessions.spoken("Codex. Trace Review") == "c Trace Review")
assert(sessions.spoken("CODEX") == "c ")
assert(sessions.spoken("Clanker, stream deck") == "clanker stream deck")
assert(sessions.spoken("Apps Safari") == "a Safari")
assert(sessions.spoken("Network Watch") == "Network Watch")
assert(sessions.spoken("Codexical things") == "Codexical things")
assert(sessions.spoken("Codex2") == "Codex2")
assert(sessions.spoken("Where is Codex?") == "Where is Codex?")
local pending
hs = {task = {new = function(_, fn, args)
    pending = fn
    assert(args[#args] == "-query")
    return {start=function() return true end, isRunning=function() return true end, terminate=function() end}
end}}
local cancel = sessions.search("codex", "-query", 1, function() error("stale query") end)
cancel()
pending(0, "")
print("Spoken routes, fallback and stale filtering passed")
