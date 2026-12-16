"""Real projects built from the real template with bin/starter, for the tests that
check what a build installs (test_e2e.py, test_agent_docs.py)."""
import subprocess
from pathlib import Path

STARTER = Path(__file__).resolve().parent.parent / "bin" / "starter"


def run_starter_ok(*args) -> None:
    """Run bin/starter with args; a non-zero exit raises AssertionError naming the exit
    code and holding the output."""
    r = subprocess.run([str(STARTER), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(f"{r.returncode} != 0 : {r.stdout}{r.stderr}")


def new_project(proj: Path, *args) -> Path:
    """Build a project at proj (project demo, prefix DM) with args, and return proj."""
    run_starter_ok("new", str(proj), "--project", "demo", "--prefix", "DM", *args)
    return proj
