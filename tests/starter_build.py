"""Real projects built from the real template with bin/starter, for the tests that
check what a build installs, and the environment to run a build's scripts in."""
import os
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


def project_env(home: Path) -> dict:
    """The environment to run a build's scripts in: this process's, less every GIT_*
    variable (a hook's would point git at this repo), with HOME set to home, so
    27-read-cap never reads this machine's ~/.claude/CLAUDE.md. XDG_CACHE_HOME keeps
    this machine's cache folder, so uvx finds the tools it already fetched."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.setdefault("XDG_CACHE_HOME", os.path.join(os.path.expanduser("~"), ".cache"))
    env["HOME"] = str(home)
    return env
