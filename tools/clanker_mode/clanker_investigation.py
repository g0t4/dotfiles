"""Turn-local investigation boundaries in the live Clanker conversation."""

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool


class Investigation:
    def __init__(self, session):
        self.session = session
        self.start = None
        self.keep = None
        self.tools = {
            t.name: t
            for t in (tool(self.begin_investigation), tool(self.conclude_investigation))
        }

    def begin_investigation(self, purpose: str) -> str:
        """Explore a question before noisy searches, especially when starting with little context.
        Call alone. You keep working in this shell. Call conclude_investigation alone this turn
        to replace the exploration with findings. All side effects and the full trace persist.
        """
        if self.start is not None:
            raise ValueError(
                "Already investigating. Conclude the current investigation first."
            )
        if not purpose.strip():
            raise ValueError("Give a purpose for the investigation.")
        self.start = self.session.messages[-1]
        self.reminded = False
        return (
            f"Investigation {self.start['sequence']} open. Explore now, then call "
            "conclude_investigation with what you need to continue before answering."
        )

    def remind_before_answer(self):
        if self.reminded:
            raise RuntimeError(
                "Investigation still open after reminder. Expected conclude_investigation. "
                "Full conversation retained."
            )
        self.reminded = True
        self.session.add_message(
            HumanMessage(
                "Clanker reminder: your investigation is still open. Check whether the evidence "
                "answers the user's exact request. Investigate further if needed, then call "
                "conclude_investigation alone with your findings and any uncertainties. "
                "Give your final answer after the investigation closes."
            ),
            synthetic=True,
            steering=True,
            investigation_reminder=True,
        )

    def conclude_investigation(self, findings: str) -> str:
        """Call alone to resume from begin_investigation with only these findings.
        Summarize relevant user corrections, paths, evidence and side effects. Empty findings discard the exploration.
        """
        if self.start is None:
            raise ValueError("No open investigation. Call begin_investigation first.")
        seq = self.start["sequence"]
        self.keep = bool(findings.strip())
        if not self.keep:
            return f"Discarded investigation {seq}."
        return (
            f"Investigation {seq} concluded. Intermediate messages removed to conserve context. "
            f"Full trace: {self.session.path}, sequence {seq} onward."
        )

    def open_for_user(self):
        """Start before the first inference, with the same protocol as a model call."""
        call = dict(
            name="begin_investigation",
            args={"purpose": "Gather context for the user's request"},
            id=f"investigate_{self.session.sequence}",
        )
        self.session.add_message(
            AIMessage(content="", tool_calls=[call]), synthetic=True
        )
        result = self.begin_investigation(**call["args"])
        self.session.add_message(
            ToolMessage(content=result, tool_call_id=call["id"], name=call["name"]),
            synthetic=True,
        )

    def merge_if_ready(self):
        # Wait for the real, size-bounded conclude result to hit the trace.
        if self.keep is None:
            return
        messages = self.session.messages
        index = messages.index(self.start)
        # Both boundaries are standalone calls. Keep their original request/result
        # pairs so the model sees its own findings in the closing call exactly once.
        merge = self.session.append(
            "context_investigation",
            turn_id=self.session.turn,
            begin_sequence=self.start["sequence"],
            result_sequence=messages[-1]["sequence"],
            kept=self.keep,
            projection="boundary_pairs",
        )
        if self.keep:
            del messages[index + 2 : -2]
        else:
            del messages[index:]
        self.start = self.keep = None
        return merge["kept"]
