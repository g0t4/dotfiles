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
local choices=actions.choices(context)
assert(#choices==2 and choices[2].action=='restart_app')
assert(choices[1].action=='close_other_reels' and choices[1].app_context==context)
local quits=0
local other={pid=function() return 456 end,bundleID=app.bundleID,kill=function() quits=quits+1 end}
local unrelated={pid=function() return 789 end,bundleID=function() return 'other' end}
hs.application.applicationsForBundleID=function(id)
    assert(id==app:bundleID())
    return {other, app, unrelated}
end
hs.application.frontmostApplication=function() return other end
assert(actions.closeOtherReels(context) and quits==1)
assert(not actions.closeOtherReels({source='pip-rot', pid=321}))
assert(not actions.closeOtherReels({source='slop-reel', pid=999}) and quits==1)
hs.application.frontmostApplication=function() return app end
local savedOpen,savedRename=io.open,os.rename
local destination
io.open=function(path,mode)
    assert(path:match('/slop%-reel/request%-321.json.tmp$') and mode=='w')
    return {write=function(_,text) assert(text=='restart') end,close=noop}
end
os.rename=function(_,target) destination=target;return true end
assert(actions.restart(context))
assert(destination:match('/slop%-reel/request%-321.json$'))
local read,encode=hs.json.read,hs.json.encode
hs.json.read=function(path)
    assert(path:match('context%-456.json$'))
    return {source='slop-reel',pid=456,capabilities={'restart','quit'}}
end
hs.json.encode=function(request)
    assert(request.pid==456 and request.command=='quit' and request.version==1)
    return 'quit'
end
io.open=function(path,mode)
    assert(path:match('/slop%-reel/request%-456.json.tmp$') and mode=='w')
    return {write=function(_,text) assert(text=='quit') end,close=noop}
end
assert(actions.closeOtherReels(context) and quits==1)
assert(destination:match('/slop%-reel/request%-456.json$'))
destination=nil
assert(actions.closeOtherReelsFromFocus())
assert(destination:match('/slop%-reel/request%-456.json$'))
hs.application.frontmostApplication=function() return unrelated end
assert(not actions.closeOtherReelsFromFocus())
hs.application.frontmostApplication=function() return app end
hs.json.read,hs.json.encode=read,encode
context.pid=999
assert(provider.capture()==nil)
assert(not actions.restart(context))
io.open,os.rename=savedOpen,savedRename
print('PASS: Slop Reel app context, restart capability, private request path, stale PID rejection')
