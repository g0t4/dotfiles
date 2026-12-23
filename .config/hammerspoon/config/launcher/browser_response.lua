local M = {}

-- Run before the preview executes any scripts. Capture source, not a painted canvas.
M.capture = [=[
(function () {
  const content = document.getElementById('content');
  const examples = content.querySelectorAll('pre > code.language-html, pre > code.language-svg');
  const source = examples.length === 1 ? examples[0].textContent : content.innerHTML;
  if (/^\s*(?:<!doctype\s+html|<html\b)/i.test(source)) return source;
  const page = document.implementation.createHTMLDocument('Launcher response');
  page.head.innerHTML = '<meta charset="utf-8"><title>Launcher response</title>';
  page.head.append(document.querySelector('head style').cloneNode(true));
  page.body.innerHTML = '<div id="scroll"><div id="content"></div></div>';
  page.getElementById('content').innerHTML = source;
  return '<!doctype html>\n' + page.documentElement.outerHTML;
})()
]=]

local html, shortcut
local function open()
    if not html then return end
    local path = hs.fs.temporaryDirectory() .. "/launcher-" .. hs.host.uuid() .. ".html"
    local file, err = io.open(path, "w")
    if not file then return hs.alert.show(err) end
    local written = file:write(html)
    if not file:close() or not written then
        os.remove(path)
        return hs.alert.show("Could not save Launcher response")
    end
    local browser = hs.urlevent.getDefaultHandler("https")
    if not browser or not hs.urlevent.openURLWithBundle("file://" .. path, browser) then
        hs.alert.show("Could not open Launcher response")
    end
end

local toolbar
function M.reset()
    html = nil
    if shortcut then shortcut:delete(); shortcut = nil end
    if toolbar then toolbar:modifyItem({id="browser", enable=false}) end
end

function M.attach(view)
    toolbar = toolbar or hs.webview.toolbar.new("LauncherResponse", {
        {id="browser", label="Open in browser  ⇧⌘O", enable=false, fn=open,
         tooltip="Open the response or run its single HTML or SVG example in your browser"},
    }):displayMode("label")
    view:attachedToolbar(toolbar)
end

function M.ready(source)
    if type(source) ~= "string" or html then return end
    html = source
    toolbar:modifyItem({id="browser", enable=true})
    shortcut = hs.hotkey.bind({"cmd", "shift"}, "o", open)
end

return M
