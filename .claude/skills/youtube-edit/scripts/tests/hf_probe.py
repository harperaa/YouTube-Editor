"""Run one script's own hf() (the pinned HyperFrames launcher) against a given skill folder, without running the script.
Usage: python3 hf_probe.py <script.py> <skill dir>   prints ARGV [...] or the script's refusal (test_security.py)."""
import ast, json, os, sys

script, skill = sys.argv[1], sys.argv[2]
tree = ast.parse(open(script).read())
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "hf")
ns = {"os": os, "sys": sys, "json": json, "SKILL": skill}
exec(compile(ast.Module([fn], []), script, "exec"), ns)
print("ARGV", ns["hf"]("--version"))
