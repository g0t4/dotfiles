; Extends the Python grammar's bundled highlight query.
; Later patterns win when their captures cover the same span.

(class_definition name: (identifier) @type.definition)
(call function: (identifier) @function.call)
(call function: (attribute attribute: (identifier) @function.method.call))

(decorator) @variable
(decorator "@" @decorator)
(decorator (identifier) @decorator)
(decorator (attribute attribute: (identifier) @decorator))
(decorator (call function: [
  (identifier) @decorator
  (attribute attribute: (identifier) @decorator)
]))

(module . (comment)* . (expression_statement [(string) (concatenated_string)] @string.documentation))
(class_definition
  body: (block . (comment)* . (expression_statement [(string) (concatenated_string)] @string.documentation)))
(function_definition
  body: (block . (comment)* . (expression_statement [(string) (concatenated_string)] @string.documentation)))

["and" "in" "is" "not" "or" "not in" "is not"] @keyword
[(none) (true) (false)] @keyword
[(type_conversion) (format_specifier)] @string.interpolation
["." "," ":" ";" "(" ")" "[" "]" "{" "}"] @punctuation
(interpolation "{" @punctuation.special "}" @punctuation.special)
(ERROR) @error
