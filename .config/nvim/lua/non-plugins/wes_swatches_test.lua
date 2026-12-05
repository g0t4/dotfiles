local swatches = require("non-plugins.wes_swatches")

describe("Wes YAML swatches", function()
    it("paints only exact quoted RGB values and reports byte columns", function()
        local source = [=[
dark: '#1f2229'
é: "#ABCDEF"
# commented: '#abcdef'
long: '#12345678'
short: '#123'
plain: "#123456 suffix"
]=]
        local parser = vim.treesitter.get_string_parser(source, "yaml")
        local results = {}
        swatches.each(source, parser:parse()[1], nil, nil, function(...)
            results[#results + 1] = { ... }
        end)
        assert.same({
            { 0, 7, "#ffffff", "#1f2229" },
            { 1, 5, "#000000", "#abcdef" },
        }, results)
    end)
end)
