local m = dofile(".config/hammerspoon/config/launcher/semantic.lua")
local run, finish, args, stopped
hs = {
    image = {iconForFile = function(path) return path end, imageFromPath = function() return "thumbnail" end},
    fs = {attributes = function() return true end},
    timer = {doAfter = function(_, fn) run = fn; return {stop = function() stopped = true end} end},
    task = {new = function(cmd, fn, argv)
        finish, args = fn, argv
        return {start = function() return true end, terminate = function() stopped = true end}
    end},
    json = {decode = function() return {{root="/a", path="file.lua", line=9, text="hello\nthere", model="jina",kind="text"}} end},
}
local latest
local function receive(id, rows) assert(id == 7); latest = rows[1] end
local cancel = m.search("--index foo", 7, receive)
run()
assert(args[2]=="--" and args[3]=="--index foo")
cancel()
finish(0,"[]","")
assert(stopped and latest.path == nil)
m.search("hi", 7, receive)
run()
finish(0,"[]","")
assert(latest.text == "hello there" and latest.path=="/a/file.lua")
assert(m.open(latest) and args[1]=="/a/file.lua:9")
local video = m.choice({root="/a",path="movie.mov",kind="video",id="abc",model="jina", start=0,["end"]=10})
assert(video.image=="thumbnail" and m.open(video) and args[1]=="--start=0")
print("semantic launcher tests passed")
local panel = dofile(".config/hammerspoon/config/launcher/semantic_panel.lua")
assert(latest.grepHit.text == nil)
local html = panel.html({path="<script>", model="jina", start=10, ["end"]=20, score=0.1234, is_test=false}, 2)
assert(html:find("&lt;script&gt;") and html:find("10–20 s") and html:find("false"))
assert(not html:find("<script>"))
