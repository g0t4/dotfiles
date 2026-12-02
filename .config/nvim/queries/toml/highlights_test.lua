local assert = require("luassert")
local ts = vim.treesitter

local directory = vim.fs.dirname(debug.getinfo(1, "S").source:sub(2))
local query = ts.query.parse("toml", table.concat(vim.fn.readfile(directory .. "/highlights.scm"), "\n"))

local function captures(source)
    local tree = ts.get_string_parser(source, "toml"):parse()[1]
    local matches = {}
    for id, node, metadata in query:iter_captures(tree:root(), source) do
        matches[#matches + 1] = {
            capture = query.captures[id],
            text = ts.get_node_text(node, source),
            priority = tonumber((metadata[id] or {}).priority),
        }
    end
    return matches
end

describe("TOML highlight queries", function()
    it("captures a bare_key section header", function()
        assert.same({
            { capture = "section_header", text = "project", priority = 105 },
        }, captures([[
[project]
name = "example"
]]))
    end)

    it("captures entire dotted_key(s) section header", function()
        assert.same({
            { capture = "section_header", text = "tool.setuptools.packages.find", priority = 105 },
        }, captures([[
[tool.setuptools.packages.find]
include = ["wes*"]
namespaces.enabled = true
]]))
    end)

    it("captures quoted_key section headers", function()
        assert.same({
            { capture = "section_header", text = '"project"', priority = 105 },
        }, captures([[
["project"]
name = "foo"
version = "0.0.0"
]]))
    end)
end)
