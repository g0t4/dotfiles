local assert = require("luassert")
local ts = vim.treesitter
local directory = vim.fs.dirname(debug.getinfo(1, "S").source:sub(2))
local query = ts.query.parse("diff", table.concat(vim.fn.readfile(directory .. "/highlights.scm"), "\n"))

describe("diff highlight queries", function()
    it("distinguishes file metadata, hunk headers, additions, and deletions", function()
        local source = [[
diff --git a/a b/a
index 1234567..abcdef0 100644
--- a/a
+++ b/a
@@ -1,2 +1,2 @@
 context
-old
+new
]]
        local tree = ts.get_string_parser(source, "diff"):parse()[1]
        local matches = {}
        for id, node in query:iter_captures(tree:root(), source) do
            matches[#matches + 1] = { query.captures[id], ts.get_node_text(node, source) }
        end
        assert.same({
            { "diff.header", "diff --git a/a b/a" },
            { "diff.header", "index 1234567..abcdef0 100644" },
            { "diff.minus", "--- a/a" },
            { "diff.plus", "+++ b/a" },
            { "diff.delta", "@@ -1,2 +1,2 @@" },
            { "diff.minus", "-old" },
            { "diff.plus", "+new" },
        }, matches)
    end)
end)
