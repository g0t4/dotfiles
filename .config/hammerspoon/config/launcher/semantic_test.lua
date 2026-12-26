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
assert(latest.grepHit.line == 9 and not m.open(latest))
assert(args[1] == "--json") -- no editor task launched
local video = m.choice({root="/a",path="movie.mov",kind="video",id="abc",model="jina", start=0,["end"]=10})
assert(video.image=="thumbnail" and m.open(video) and args[1]=="--start=0")
for _, mode in ipairs({"video", "audio", "fused"}) do
    local choice = m.choice({root="/a",path="movie.mov",kind="video",id="abc",model="jina",modality=mode,start=7.63,["end"]=10})
    assert(choice.subText:find("/" .. mode, 1, true) and choice.grepHit.modality == mode)
    assert(m.open(choice) and args[1] == "--start=7.63")
end
local panel = dofile(".config/hammerspoon/config/launcher/semantic_panel.lua")
assert(latest.grepHit.text == nil)
local html = panel.html({path="<script>", model="jina", start=10, ["end"]=20, score=0.1234, is_test=false}, 2)
assert(html:find("&lt;script&gt;") and html:find("10–20 s") and html:find("false"))
assert(not html:find("<script>"))

local row, shown, deleted = nil, 0, 0
local chooser = {
    isVisible = function() return true end,
    selectedRowContents = function() return row end,
    selectedRow = function() return 1 end,
}
hs.screen = {mainScreen = function() return {frame = function() return {x=0,y=0,w=1920,h=1080} end} end}
hs.drawing = {windowLevels = {floating=1}}
hs.timer.doEvery = function() return {stop=function() end} end
hs.webview = {windowMasks={nonactivating=1}, new=function()
    return {windowStyle=function() end, level=function() end, html=function() end,
        show=function() shown=shown+1 end, delete=function() deleted=deleted+1 end}
end}
assert(not panel.open(chooser))
row = {text="Searching…"}
assert(not panel.open(chooser))
row = video
row.grepHit.score = 0.24
assert(panel.open(chooser) and shown == 1)
assert(panel.toggle(chooser, true) and shown == 1 and deleted == 0)
assert(panel.toggle(chooser, false) and deleted == 1)
assert(panel.toggle(chooser, true) and shown == 2)
panel.close()
print("semantic launcher tests passed")

assert(latest.grepCode=="hello\nthere")
local source = panel.source({path="file<&>.lua",line=9}, "<script>\n\nreturn 1\n")
assert(source:find("file&lt;&amp;&gt;.lua") and source:find("&lt;script&gt;"))
assert(source:find("<i>9</i>") and source:find("<i>11</i>"))
assert(not source:find("<script>"))
local layout = dofile(".config/hammerspoon/config/launcher/layout.lua")
for _, height in ipairs({768,1080,1440}) do
    local frame, preview = layout.frames({x=-1920,y=22,w=1920,h=height})
    assert(frame.y + frame.h == height+22-8 and preview.y + preview.h < frame.y)
    assert(frame.x == preview.x and frame.w == preview.w and preview.h > 200)
end

local record = {path="example.jsonl",line=42,part=2,parts=3}
local expanded = panel.source(record, "first\nsecond")
assert(expanded:find("JSONL · LINE 42 · PART 2/3"))
assert(expanded:find("<i>1</i>") and not expanded:find("<i>43</i>"))

local scope = m.choice({alias="sample", root="/tmp/course videos"})
assert(scope.grepQuery == "sg /root:sample " and not scope.grepHit)
assert(scope.subText:find("/tmp/course videos", 1, true))
