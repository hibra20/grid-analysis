"""Reject local instruction files and conversation notes in the Git index."""

from pathlib import Path
import subprocess
import sys
from release_policy import instruction_path


def violations(root):
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], check=True, stdout=subprocess.PIPE
    )
    # Existing engineering TODO documentation is not a prompt. Root working notes are local.
    return [
        name
        for name in result.stdout.decode().split("\0")
        if name and instruction_path(name)
    ]


def main():
    root = Path(__file__).resolve().parents[1]
    found = violations(root)
    if found:
        print(
            "Local instruction or working-note files are tracked in Git:",
            file=sys.stderr,
        )
        print("\n".join("  " + name for name in found), file=sys.stderr)
        print(
            "Remove them from the index without deleting the local files before committing.",
            file=sys.stderr,
        )
        return 1
    print(
        "Repository policy passed: no instruction files or local working notes in the Git index."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
