local assert = require("luassert")
local ts = vim.treesitter

local directory = vim.fs.dirname(debug.getinfo(1, "S").source:sub(2))
local query = ts.query.parse("toml", table.concat(vim.fn.readfile(directory .. "/highlights.scm"), "\n"))

local function captures(source)
    local tree = ts.get_string_parser(source, "toml"):parse()[1]
    local matches = {}
    for id, node in query:iter_captures(tree:root(), source) do
        matches[#matches + 1] = {
            capture = query.captures[id],
            text = ts.get_node_text(node, source),
        }
    end
    return matches
end

describe("TOML highlight queries", function()
    it("captures a bare section header", function()
        assert.same({
            { capture = "section_header_unified", text = "project" },
        }, captures([[
[project]
name = "example"
]]))
    end)

    it("captures the entire dotted section header", function()
        assert.same({
            { capture = "section_header_unified", text = "tool.setuptools.packages.find" },
        }, captures([[
[tool.setuptools.packages.find]
include = ["wes*"]
namespaces.enabled = true
]]))
    end)
end)
