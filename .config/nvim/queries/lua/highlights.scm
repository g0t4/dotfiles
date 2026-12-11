; extends
; inherits: shared
;
; The annotation patterns used to be duplicated here inline; they now live in
; queries/shared/highlights.scm (which lua's (comment) node can inherit -- the
; markdown grammar can't, see queries/html/highlights.scm for why markdown
; comments get colored through the html injection instead).
; TODO consider dropping this file entirely once it has no lua-specific patterns

; Assignment targets: the LHS of a write stands out from reads (which stay
; @variable). The grammar nests local declarations under assignment_statement
; too, so one pattern covers both `x = 1` and `local x = 1`. Capturing the
; whole LHS expression keeps targets like x.y or t["k"] fully visible.
; for loops use for_numeric_clause (not assignment_statement), so loop
; variables are intentionally left alone.
; Priority 300 (language-specific convention, see queries/shared): wins over
; the default 100 @variable capture on the same node.
(assignment_statement
  (variable_list
    name: (_) @variable.assignment)
  (#set! priority 300))
