"""Enable Wes highlighting in Prompt Toolkit's editable command buffer."""

from xonsh.built_ins import XSH
from xonsh.events import events


XSH.env.register(
    "WES_XONSH_LIVE_HIGHLIGHT",
    type="bool",
    default=True,
    doc="Apply Wes Tree-sitter colors to the editable command line after a typing pause.",
)


@events.on_ptk_create
def _wes_install_prompt_highlight(prompter, **_):
    from prompt_toolkit.layout.controls import BufferControl

    from wes_prompt_highlight import WesInputLexer

    for control in prompter.layout.find_all_controls():
        if isinstance(control, BufferControl) and control.buffer is prompter.default_buffer:
            if not isinstance(control.lexer, WesInputLexer):
                # Install outside DynamicLexer so the buffer sees the revision
                # change when the worker finishes coloring the same text.
                control.lexer = WesInputLexer(control.buffer, control.lexer, XSH.env)
                prompter.app.before_render.add_handler(control.lexer.before_render)
            break
