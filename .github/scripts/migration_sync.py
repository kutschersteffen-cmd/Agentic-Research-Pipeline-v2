"""A PR that adds or changes an Alembic revision must contain current `main`.

`migration_sync.py <base> <head>` exits 1 when `head` changes a file under backend/migrations/versions/ and `base`
(origin/main) is not an ancestor of `head`: two such PRs merged side by side make two Alembic heads. Other PRs may be
behind `main`. `--selftest` checks it on a throwaway repo.
"""
import subprocess
import sys
import tempfile

VERSIONS = "backend/migrations/versions"


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def stale_migration_files(base, head, cwd=None):
    """The migration files `head` changes, if `base` is missing from its history; else an empty list."""
    if git("merge-base", "--is-ancestor", base, head, cwd=cwd).returncode == 0:
        return []
    changed = git("diff", "--name-only", f"{base}...{head}", "--", VERSIONS, cwd=cwd)
    if changed.returncode != 0:
        sys.exit(f"git diff {base}...{head} failed: {changed.stderr.strip()}")
    return changed.stdout.split()


def selftest():
    with tempfile.TemporaryDirectory() as d:
        def run(*args):
            r = git("-c", "user.name=t", "-c", "user.email=t@t", *args, cwd=d)
            assert r.returncode == 0, r.stderr

        def commit(path):
            full = f"{d}/{path}"
            subprocess.run(["mkdir", "-p", full.rsplit("/", 1)[0]], check=True)
            open(full, "a").write("x\n")
            run("add", "-A")
            run("commit", "-qm", path)

        run("init", "-q", "-b", "main")
        commit("README.md")
        run("checkout", "-qb", "mig")
        commit(f"{VERSIONS}/0001_x.py")
        run("checkout", "-qb", "docs", "main")
        commit("docs/a.md")
        run("checkout", "-q", "main")
        commit(f"{VERSIONS}/0002_y.py")  # main moves on: both branches are now behind
        run("checkout", "-qb", "synced", "mig")
        run("merge", "-q", "--no-edit", "main")
        assert stale_migration_files("main", "mig", d) == [f"{VERSIONS}/0001_x.py"]
        assert stale_migration_files("main", "docs", d) == []  # behind, no migration: fine
        assert stale_migration_files("main", "synced", d) == []  # migration, up to date: fine
        assert stale_migration_files("main", "main", d) == []
    print("migration_sync selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    elif len(sys.argv) == 3:
        files = stale_migration_files(sys.argv[1], sys.argv[2])
        if files:
            print(f"This PR changes Alembic revisions ({', '.join(files)}) but is behind {sys.argv[1]}.\n"
                  f"Merge {sys.argv[1]} into the branch (or rebase), re-check `alembic heads` shows one head, "
                  "and push.")
            sys.exit(1)
        print("migration check: ok")
    else:
        sys.exit(__doc__)
