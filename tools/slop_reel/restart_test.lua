local noop = function() end
package.loaded['config.logs'] = {hammerspoons=function() return setmetatable({}, {__index=function() return noop end}) end}
local context={version=1,kind='app',source='slop-reel',pid=321,paths={},capabilities={'restart'}}
local app={bundleID=function() return 'com.g0t4.slop-reel' end,pid=function() return 321 end,
    focusedWindow=function() return {title=function() return 'Slop Reel — lesson.mp4' end} end}
hs={application={frontmostApplication=function() return app end,applicationForPID=function(pid) return pid==321 and app end},
    image={imageFromName=noop},alert={show=noop},json={read=function(path)
        assert(path:match('/slop%-reel/context%-%d+.json$')); return context
    end,encode=function(request)
        assert(request.version==1 and request.pid==321 and request.command=='restart'); return 'restart'
    end}}
local provider=dofile('.config/hammerspoon/config/launcher/action_context.lua')
assert(provider.capture()==context)
local actions=dofile('.config/hammerspoon/config/launcher/app_actions.lua')
assert(#actions.choices(context)==1 and actions.choices(context)[1].subText:match('Slop Reel'))
local savedOpen,savedRename=io.open,os.rename
local destination
io.open=function(path,mode)
    assert(path:match('/slop%-reel/request%-321.json.tmp$') and mode=='w')
    return {write=function(_,text) assert(text=='restart') end,close=noop}
end
os.rename=function(_,target) destination=target;return true end
assert(actions.restart(context))
assert(destination:match('/slop%-reel/request%-321.json$'))
context.pid=999
assert(provider.capture()==nil)
assert(not actions.restart(context))
io.open,os.rename=savedOpen,savedRename
print('PASS: Slop Reel app context, restart capability, private request path, stale PID rejection')
