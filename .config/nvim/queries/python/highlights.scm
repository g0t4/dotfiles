; extends
; inherits: shared

; Assignment targets: the LHS of a write (and augmented assignment) stands
; out from reads (which stay @variable). Capturing the whole LHS expression
; keeps targets like self.foo or items[0] fully visible.
; Priority 300 (language-specific convention, see queries/shared): wins over
; the default 100 captures on the same node.
(assignment
  left: (_) @variable.assignment
  (#set! priority 300))

(augmented_assignment
  left: (_) @variable.assignment
  (#set! priority 300))


; FYI - dump list of available directives and predicates (plugins can add new)
;  vim.treesitter.query.list_directives()
;  vim.treesitter.query.list_predicates()


; TODO REMOVE THE FOLLOWING LATER... conceal examples:
; (expression_statement (call) @conceal  (#set! conceal ""))
;
; hide entire line w/ conceal_lines=
; (([ "(" ")" ]) @myconceal (#set! conceal_lines ""))
; hide just ONE CHAR w/ conceal=
; (([ "(" ")" ]) @myconceal (#set! conceal "|"))
; set conceallevel=0 ; disabled conceal
; set conceallevel=1 ; replace with single char (if "" no replace char => uses listchars)
; set conceallevel=2 ; replace with single char (if "" no replace char => hide)
; set conceallevel=3 ; completely hide all
;
; only first char used:
; ("!=" @ne_operator (#set! conceal "≠foo"))
; ("!=" @ne_operator (#set! conceal_lines ""))
