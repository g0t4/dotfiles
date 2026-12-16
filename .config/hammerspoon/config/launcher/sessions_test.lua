local sessions = dofile(".config/hammerspoon/config/launcher/sessions.lua")
assert(sessions.spoken("Codex. Trace Review") == "c Trace Review")
assert(sessions.spoken("CODEX") == "c ")
assert(sessions.spoken("Clanker, stream deck") == "clanker stream deck")
assert(sessions.spoken("Clinker, Stream Deck") == "clanker Stream Deck")
assert(sessions.spoken("find clinker") == "find clinker")
assert(sessions.spoken("Clinker2") == "Clinker2")
assert(sessions.direct("CLINKER!") == "clanker")
assert(not sessions.direct("Clinker stream deck"))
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

assert(sessions.direct("Codex.") == "codex")
assert(sessions.direct("CLANKER") == "clanker")
assert(not sessions.direct("Codex in dotfiles"))
assert(not sessions.direct("Clanker stream deck"))
assert(not sessions.direct("Apps"))
assert(sessions.parse("codex") == "codex")
assert(sessions.parse("clanker") == "clanker")
assert(not sessions.parse("c"))
local args, rows
hs.task.new = function(_, fn, argv)
    pending, args = fn, argv
    return {start = function() return true end}
end
hs.json = {decode = function(data) return data end}
local function show(_, entries) rows = entries end
sessions.search("codex", "", 2, show)
pending(0, {{id="test", title="Saved", cwd="/tmp", updated="now"}})
assert(rows[1].sessionDirectory:match("/dotfiles$") and rows[2].sessionID == "test")
sessions.search("clanker", "In ask openai", 3, show)
assert(args[2] == "repos" and args[5] == "ask openai")
pending(0, {{cwd="/tmp/a b"}})
sessions.open(rows[1])
assert(args[2] == "new" and args[3] == "clanker" and args[5] == "/tmp/a b")
