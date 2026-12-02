;; extends
;; inherits: shared

; target section headers like `[project]` in pyproject.toml
(table
  "["

   [
     (bare_key)
     (dotted_key)
     (quoted_key)
   ] @section_header_unified

  "]")
; TODO add tests of this first (to make sure capture names match on an real example)
; TODO then add a quoted header (wes will add this test) and show it failing first then add alternative case above and see test passing
