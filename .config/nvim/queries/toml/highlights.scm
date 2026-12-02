;; extends
;; inherits: shared

; target section headers like `[project]` in pyproject.toml
((table
   "["
   [
     (bare_key)
     (dotted_key)
     (quoted_key)
   ] @section_header
   "]")
 (#set! @section_header priority 105))
