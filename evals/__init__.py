"""Evals by name, in the order they are reported. Each module has `run() -> EvalResult`."""
EVALS = {
    "planted": "evals.planted",      # E1
    "identity": "evals.identity",    # E2
    "sybil": "evals.sybil",          # E3
    "honest": "evals.honest",        # E4
    "recall": "evals.recall",        # E5
    "faults": "evals.faults",        # E6, uses AI
    "hiring": "evals.hiring",        # E7, uses AI
    "collusion": "evals.collusion",  # E8
    "orders": "evals.orders",        # E9, uses AI
}
