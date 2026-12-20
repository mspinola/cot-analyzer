"""This app must not import the strategy layer.

cot-analyzer sits at the end of cotdata <- cotmetrics <- cot-analyzer and is public. npf
(formerly `pardo`) is the private strategy repo and is not a dependency, so an import of
it cannot succeed on a deployment. One did live here: the admin page's manual poll
imported `pardo.deploy.predict` inside a try/except, which failed on every click after
the package was renamed and left nothing but a log line. A lazy import inside a function
is exactly the form that survives a rename unnoticed, so this reads every import in
src/, wherever it sits.
"""
import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"
FORBIDDEN = {"npf", "pardo", "livebook", "crucible", "crucible_stack"}


def test_src_imports_no_strategy_or_validation_package():
    hits = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots = {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots = {node.module.split(".")[0]}
            else:
                continue
            for root in sorted(roots & FORBIDDEN):
                hits.append(f"{path.relative_to(SRC)}:{node.lineno} imports {root}")
    assert not hits, "strategy-layer imports in src/:\n  " + "\n  ".join(hits)
