; extends
; inherits: shared
;
; Comment annotation colors (TODO/FYI/PRN/*** etc) for html (comment) nodes.
;
; FYI why this file exists: markdown's <!-- TODO --> comments parse as
;   (html_block) in the markdown grammar, which has no (comment) node of its
;   own -- and #match? predicates misbehave on injection SOURCE nodes (they
;   evaluate against the wrong text on (html_block), verified empirically).
;   But the bundled markdown injections.scm injects every html_block as html,
;   and the html grammar's (comment) node covers exactly "<!-- ... -->" with
;   correct text. So annotating at the html level colors markdown comments
;   through the injection -- and standalone .html files get them too.
;   This also means markdown needs no query file of its own (the shared
;   patterns can't be inherited by markdown directly: the markdown grammar
;   has no (comment) node, so inheriting shared there fails query compile
;   with `Invalid node type "comment"` -- verified empirically).
;
; FYI priority: shared sets 200, which beats the injected @comment.html
;   (default 100) so annotations win over plain comment gray on the range.
