import argparse
import sys


def clanker_box(message: str) -> str:
    lines = ["CLANKER", *message.splitlines()]
    width = max(map(len, lines))
    border = "+" + "-" * (width + 2) + "+"
    return "\n".join([border, *(f"| {line:<{width}} |" for line in lines), border])


def main() -> None:
    parser = argparse.ArgumentParser(description="Print a Clanker box to stderr.")
    parser.add_argument("message", nargs="+", help="One argument per line")
    args = parser.parse_args()
    print(clanker_box("\n".join(args.message)), file=sys.stderr)


if __name__ == "__main__":
    main()
