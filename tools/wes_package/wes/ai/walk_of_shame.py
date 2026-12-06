import argparse
import os
import sys

from rich.text import Text

from wes.ai.models import connect
from wes.printing.message_panel import MessagePanel
from wes.printing.print import make_console


def walk_of_shame(prompt: str, *, width: int = 80) -> MessagePanel:
    from langchain_openai_compatible import ChatOpenAICompatible

    model = connect(
        os.getenv("CLANKER_BASE_URL", "http://ask.lan:8014/v1"),
        os.getenv("CLANKER_MODEL"),
        os.getenv("CLANKER_API_KEY", "none"),
        "CLANKER_MODEL",
        client_class=ChatOpenAICompatible,
        timeout=4,
        reasoning_effort="none",
        temperature=1,
        max_tokens=100,
    )
    response = model.invoke([
        ("system", "You are Clanker, Wes's snarky shell assistant. Give Wes a "
         "short, playful roast about the specific thing he did. Aim for one "
         "original punch line using only the supplied facts. Return only the roast."),
        ("human", prompt),
    ])
    roast = " ".join(response.text.split())
    if not roast:
        raise ValueError("Clanker returned an empty roast")
    return MessagePanel(Text(f"{roast}\nWant my help, loser?"), "🖕 Clanker 🖕", "yellow", width)


def main() -> int:
    parser = argparse.ArgumentParser(description="Have Clanker roast Wes.")
    parser.add_argument("prompt")
    args = parser.parse_args()
    console = make_console(sys.stderr)
    try:
        console.print(walk_of_shame(args.prompt, width=console.width))
    except Exception as error:
        print(f"Clanker unavailable ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
