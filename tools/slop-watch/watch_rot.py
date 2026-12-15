"""Pip Rot checks share the system process sample, never watch the tree."""


def context(rates):
    return {
        f"{name} [{pid}]": round(cpu, 1)
        for (pid, _, name), cpu in rates.items()
        if name in ("Pip Rot", "fseventsd")
    }


# On the affected folder the idle loop measured 4–6% even before expansion.
CPU_RULES = {"Pip Rot": ((3, 600),)}
