describe('command-line completion source priority', function()
    it('shows custom slash commands before paths and retains path fallback', function()
        local root = vim.fn.getcwd()
        local script = vim.fn.tempname() .. '.lua'
        local fixture = vim.fn.tempname()
        vim.fn.mkdir(fixture, 'p')
        vim.fn.writefile({}, fixture .. '/fixture.txt')
        local code = [=[
vim.opt.rtp:prepend(ROOT .. '/.config/nvim')
for _, name in ipairs({ 'nvim-cmp', 'cmp-path', 'cmp-cmdline' }) do
    vim.opt.rtp:append(vim.fn.stdpath('data') .. '/lazy/' .. name)
end
local cmp = require('cmp')
for name, module in pairs({ path = 'cmp_path', cmdline = 'cmp_cmdline' }) do
    cmp.register_source(name, require(module).new())
end
cmp.setup({ enabled = function() return vim.fn.getcmdtype() ~= '' end })
require('plugins.completions.nvim_cmp.cmdline').setup()
local calls = {}
vim.api.nvim_create_user_command('AskAgent', function() end, {
    nargs = '*',
    complete = function(lead)
        calls[#calls + 1] = lead
        local items = {}
        for _, item in ipairs({ '/low', '/high', '/file', '/tools' }) do
            if item:sub(1, #lead) == lead then items[#items + 1] = item end
        end
        return items
    end,
})
local function send(keys) vim.api.nvim_feedkeys(vim.keycode(keys), 't', false) end
local function command_menu()
    assert(cmp.visible(), 'custom completion menu is missing')
    local labels = {}
    for _, entry in ipairs(cmp.get_entries()) do
        assert(entry.source.name == 'cmdline', 'filesystem source hid command completions')
        labels[entry.completion_item.label] = true
    end
    assert(labels['/low'], 'missing /low completion')
end
local steps = {
    function() send(':') end,
    function() send('AskAgent ') end,
    function()
        assert(not cmp.visible(), 'automatic menu after whitespace')
        assert(vim.tbl_contains(calls, ''), 'generator was not called at empty lead')
        send('/')
    end,
    function()
        command_menu()
        assert(vim.tbl_contains(calls, '/'), 'generator was not called for slash')
        send('l')
    end,
    function() command_menu(); send('<Esc>') end,
    function() send(':') end,
    function() send('AskAgent ') end,
    function() send('<Tab>') end,
    function() command_menu(); send('<Esc>') end,
    function() send(':') end,
    function() send('AskAgent ' .. FIXTURE .. '/fix') end,
    function()
        assert(cmp.visible(), 'path fallback is missing')
        local found = false
        for _, entry in ipairs(cmp.get_entries()) do
            if entry.source.name == 'path' and entry.completion_item.label == 'fixture.txt' then
                found = true
            end
        end
        assert(found, 'path fallback did not offer fixture.txt')
        send('<Esc>')
    end,
    function() vim.cmd.qa({ bang = true }) end,
}
local index = 0
local function step()
    index = index + 1
    local ok, err = pcall(steps[index])
    if not ok then print('step ' .. index .. ': ' .. err); vim.cmd.cquit(); return end
    if index < #steps then vim.defer_fn(step, 300) end
end
vim.defer_fn(step, 50)
]=]
        code = 'local ROOT = ' .. string.format('%q', root)
            .. '\nlocal FIXTURE = ' .. string.format('%q', fixture) .. '\n' .. code
        vim.fn.writefile(vim.split(code, '\n', { plain = true }), script)
        local result = vim.system({ vim.v.progpath, '-n', '--clean', '--headless', '+luafile ' .. script }, {
            text = true,
        }):wait(15000)
        vim.fn.delete(script)
        vim.fn.delete(fixture, 'rf')
        assert.are.equal(0, result.code, result.stdout .. result.stderr)
    end)
end)
