local noop = function() end
local log = setmetatable({}, {__index=function() return noop end})
package.loaded['config.logs'] = {hammerspoons=function() return log end, launcher=function() return log end}
local title = '/tmp — Pip Rot'
local payload = {version=1, kind='files', source='pip-rot', pid=123,
    window_title=title, paths={"/tmp/a $ ' file"}}
local app = {bundleID=function() return nil end, pid=function() return 123 end,
    focusedWindow=function() return {title=function() return title end} end}
local actions, callback, task_args
hs = {
    application={frontmostApplication=function() return app end},
    json={read=function() return payload end},
    image={imageFromName=noop, imageFromPath=noop},
    fs={attributes=function(path, key)
        local attrs = {mode='file', size=12, modification=os.time()}
        return key and attrs[key] or attrs
    end},
    alert={show=noop},
    task={new=function(_, _, args) task_args=args; return {start=function() return true end} end},
    chooser={new=function(fn)
        callback=fn
        return setmetatable({}, {__index=function(_, key)
            if key=='choices' then return function(_, value) actions=value end end
            return noop
        end})
    end},
}
local provider = assert(loadfile('.config/hammerspoon/config/launcher/action_context.lua'))()
assert(provider.capture() == payload)
payload.pid=999; assert(provider.capture()==nil); payload.pid=123
payload.window_title='wrong'; assert(provider.capture()==nil); payload.window_title=title
local real_title=title; title='not Pip Rot'; assert(provider.capture()==nil); title=real_title
package.loaded['config.launcher.action_context']=provider
package.loaded['config.launcher.app_actions']={choices=function() return {} end}
local dropbox=assert(loadfile('.config/hammerspoon/config/launcher/dropbox.lua'))()
package.loaded['config.launcher.dropbox']=dropbox
hs.fs.pathToAbsolute=function(path)
    if path == os.getenv("HOME").."/wesdropbox" then return "/Dropbox" end
    return path
end
local file_actions=assert(loadfile('.config/hammerspoon/config/launcher/file_actions.lua'))()
file_actions.show()
for _, action in ipairs(actions) do assert(action.action~='trash', 'root fallback must not offer Trash') end
payload.selection_explicit=true
file_actions.show()
local trash
for _, action in ipairs(actions) do if action.action=='trash' then trash=action end end
assert(trash, 'explicit selection must offer Trash')
callback(trash)
assert(task_args[1]=='-F' and task_args[2]==payload.paths[1])
local prefill
for _, action in ipairs(actions) do if action.action=='terminal_with_filename' then prefill=action end end
assert(prefill)
local terminal
for _, action in ipairs(actions) do if action.action=='open_terminal' then terminal=action end end
assert(terminal.context_source=='pip-rot')
assert(terminal.paths[1]==payload.paths[1])
-- Selection is captured before the picker activates, and survives later updates.
payload={version=1,kind='files',source='pip-rot',pid=123,window_title=title,paths={'/different'}}
callback(prefill)
assert(task_args[1]:match('/iterm2/terminal_with_filename.py$') and task_args[2]=="/tmp/a $ ' file")
callback(terminal)
assert(task_args[1]=='-a' and task_args[2]=='iTerm' and task_args[3]=='/tmp')
app.bundleID=function() return 'com.apple.finder' end
hs.osascript={applescript=function() return true, {'/tmp/new\nline/', '/'} end}
local finder=provider.capture()
assert(finder.source=='finder' and finder.paths[1]=='/tmp/new\nline' and finder.paths[2]=='/')
print('PASS: context validation, wrong PID/window rejection, picker snapshot, Terminal args, Finder list preserves newlines and root')

-- Finder owns the legacy folder script. Pip Rot provides its own folder actions.
file_actions.show()
for _, action in ipairs(actions) do assert(action.action~='terminal_with_filename') end
app.bundleID=function() return 'com.g0t4.pip-rot' end
payload.selection_explicit=true
payload.paths={'/tmp/a', '/tmp/b'}
file_actions.show()
for _, action in ipairs(actions) do assert(action.action~='terminal_with_filename') end
payload.paths={'/tmp'}
hs.fs.attributes=function(_, key)
    local attrs={mode='directory', modification=os.time()}
    return key and attrs[key] or attrs
end
file_actions.show()
local here=false
for _, action in ipairs(actions) do
    assert(action.action~='terminal_with_filename' and action.action~='new_nested_folder')
    if action.action=='open_terminal' then here=true end
end
assert(here)
print('PASS: Pip Rot directories keep Open Terminal Here without the filename or Finder folder actions')

app.bundleID=function() return 'com.microsoft.Powerpoint' end
local powerpoint=provider.capture()
assert(powerpoint.kind=='app' and powerpoint.source=='powerpoint' and powerpoint.pid==123)
assert(#powerpoint.paths==0 and powerpoint.capabilities[1]=='restart')
print('PASS: PowerPoint app-only restart context')

local function offlineChoice()
    file_actions.show()
    for _, action in ipairs(actions) do
        if action.action=='dropbox_offline' then return action end
    end
end
app.bundleID=function() return 'com.g0t4.pip-rot' end
payload.paths={'/Dropbox/a','/Dropbox/b'}
payload.selection_explicit=false
assert(not offlineChoice())
payload.selection_explicit=true
local choice=assert(offlineChoice())
local requested
dropbox.offline=function(paths) requested=paths end
callback(choice)
assert(requested[1]=='/Dropbox/a' and requested[2]=='/Dropbox/b')
payload.paths={'/Dropbox/a','/Dropbox/sub/b'}
assert(not offlineChoice())
payload.paths={'/Dropbox-other/a'}
assert(not offlineChoice())
assert(dropbox.targets({source='finder',paths={'/Dropbox/files'}}))
print('PASS: Dropbox action requires an explicit same-folder Dropbox selection')
