; extends
; inherits: shared
;
; The annotation patterns used to be duplicated here inline; they now live in
; queries/shared/highlights.scm (which lua's (comment) node can inherit -- the
; markdown grammar can't, see queries/html/highlights.scm for why markdown
; comments get colored through the html injection instead).
; TODO consider dropping this file entirely once it has no lua-specific patterns
