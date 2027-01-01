"""The demo data package: one file holding a prepared ARP database and the folders its runs point to.

    python scripts/demo_pack.py export --out demo-pack.tar.gz     # where the demo was prepared
    python scripts/demo_pack.py import demo-pack.tar.gz           # in the target workspace, on an empty database

`export --pyodide FILE` also packs a Pyodide tarball; `import` then puts it in ${ARP_LAUNCH_HOME:-~/.arp}/pyodide/,
where scripts/launch_jupyter.sh looks for one when ARP_PYODIDE_SOURCE is unset.

Run from backend/. `import` needs `psql` on PATH and an empty database at ARP_POSTGRES_DSN (only extensions in it);
it restores the dump, moves every folder to the target's configured location (ARP_RUNS_DIR, ARP_DOCUMENTS_DIR, ...),
rewrites the stored paths to match, runs `arp db upgrade` and prints one `ok|FAIL <check>` line per check.
Exit 1 if any check failed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from arp.config import REPO_ROOT, Settings, get_settings
from arp.domains.stewardiq import vote_cube
from arp.platform.storage.document_blob_store import blob_store_for, upload_or_fail
from arp.platform.storage.indexing_config import IndexingConfig

# Settings fields whose folders a prepared demo writes to (the caches are left out; document_store holds parsed text,
# so the target does not have to parse the reports again)
FOLDERS = (
    "runs_dir", "documents_dir", "xbrl_dir", "publish_state_dir", "blob_store_dir", "review_quality_dir",
    "review_analytics_dir", "reports_dir", "report_images_dir", "report_templates_dir",
    "stewardship_streams_dir", "document_store_dir", "taxonomies_dir", "scorecards_dir", "schema_registry_dir",
    "portfolios_dir",
)
TEXT_SUFFIXES = {".json", ".jsonl", ".csv", ".md", ".txt", ".yaml", ".yml"}
# `arp showcase load` writes the observations from this dataset; a package made before they moved into the database
# (`simulated_observations`) has them left out, and the import writes them again
SIMULATED_DATASET = Path(__file__).resolve().parents[2] / "data" / "simulated" / "esg_simulated.csv"
# The observation files of the old portfolio store: the database holds them now, so a package leaves them out
OBSERVATION_FILES = ("datapoints", "observations_latest.json")
# Tables the checks count; a demo needs rows in each
COUNTS = ("companies", "runs", "run_results", "review_items", "review_decisions", "documents")
# Rows that name directors and officers of the company graph. A package goes to a public repository, so it may hold none of them
# (spec company-graph). What Ask ARP or an analysis saved from the graph names them too, in whichever table: PEOPLE_READ finds it in the dump.
PEOPLE = """select (select count(*) from people) + (select count(*) from blocked_people)
    + (select count(*) from change_journal where table_name in ('people', 'person_roles', 'blocked_people'))"""
PEOPLE_READ = re.compile("query_company_graph|sec_number")
INTERRUPTED = "Interrupted: still running when the demo pack was exported."


def _libpq(dsn: str) -> str:
    return dsn.replace("postgresql+psycopg://", "postgresql://", 1)


def _psql(dsn: str, sql: str) -> str:
    done = subprocess.run(["psql", _libpq(dsn), "-Atqc", sql], capture_output=True, text=True)
    if done.returncode:
        raise RuntimeError(done.stderr.strip())
    return done.stdout.strip()


def _table_with_graph_reads(dump: str) -> str | None:
    """The first table of a plain dump with a row that came from the company graph. The dump's own table definitions do not count."""
    for hit in PEOPLE_READ.finditer(dump):
        rows = dump.rfind("\nCOPY ", 0, hit.start())
        if rows > dump.rfind("\n\\.\n", 0, hit.start()) and "\n" in dump[rows + 1:hit.start()]:
            return dump[rows + 6:dump.index(" (", rows)]
    return None


def _without_own_calls(dump: str) -> str:
    """The dump without the model calls outside Argus runs (`run_id` null): they hold what people asked, and a package is public."""
    start = dump.find("\nCOPY public.model_calls (") + 1
    if not start:
        return dump
    rows, end = dump.index("\n", start) + 1, dump.index("\n\\.\n", start) + 1
    run_id = re.split(r"[(), ]+", dump[start:rows]).index("run_id") - 2  # after the words COPY and public.model_calls
    kept = [line for line in dump[rows:end].split("\n")[:-1] if line.split("\t")[run_id] != "\\N"]
    return dump[:rows] + "".join(f"{line}\n" for line in kept) + dump[end:]


def _write_simulated(settings: Settings) -> int:
    """The simulated observations of `arp showcase load` (climate and score values); one already stored is skipped."""
    from arp.showcase.load import _esg, _scores
    from arp.storage.portfolio_store_factory import build_portfolio_store

    store = build_portfolio_store(settings)
    with SIMULATED_DATASET.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return _esg(store, rows, SIMULATED_DATASET) + _scores(store, rows, SIMULATED_DATASET)


def _leave_out_blob_copies(pack: Path) -> dict[str, str]:
    """Report files that the blob store holds too (same sha256) are packed once; returns path -> sha256."""
    docs, blobs = pack / "folders" / "documents_dir", pack / "folders" / "blob_store_dir"
    copies = {}
    for f in sorted(docs.rglob("*")) if docs.is_dir() else []:
        if f.is_file():
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            if (blobs / sha[:2] / sha).is_file():
                copies[str(f.relative_to(docs))] = sha
                f.unlink()
    return copies


def export(settings: Settings, out: Path, pyodide: Path | None = None) -> int:
    dsn = settings.postgres_dsn
    if pyodide is not None and not pyodide.is_file():
        print(f"FAIL pyodide: {pyodide} is not a file")
        return 1
    if (rows := _psql(dsn, PEOPLE)) != "0":
        print(f"FAIL people: {rows} rows name people from SEC filings. A package is public: prepare it in a database without `arp db graph load-insiders`")
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        pack = Path(tmp) / "demo-pack"
        (pack / "folders").mkdir(parents=True)
        if pyodide is not None:
            (pack / "pyodide").mkdir()
            shutil.copy2(pyodide, pack / "pyodide" / pyodide.name)
        dump = subprocess.run(["pg_dump", "--no-owner", "--no-privileges", "--format=plain", "--exclude-table=schema_migrations",
                               "--exclude-table-data=company_logos", _libpq(dsn)],  # logos are trademarks, and a package is public
                              capture_output=True, text=True)
        if dump.returncode:
            print(f"FAIL pg_dump: {dump.stderr.strip()}")
            return 1
        rows = _without_own_calls(dump.stdout)
        if table := _table_with_graph_reads(rows):
            print(f"FAIL people: {table} holds what somebody read from the company graph. A package is public: delete it or use another database")
            return 1
        (pack / "db.sql").write_text(rows, encoding="utf-8")
        folders = {}
        for field in FOLDERS:
            src = Path(getattr(settings, field)).resolve()
            if src.is_dir() and any(src.iterdir()):
                skip = {"portfolios_dir": shutil.ignore_patterns(*OBSERVATION_FILES), "runs_dir": shutil.ignore_patterns("snapshots")}.get(field)  # run snapshots are rows of `run_snapshots`
                shutil.copytree(src, pack / "folders" / field, ignore=skip)
                folders[field] = str(src)
        blob_copies = _leave_out_blob_copies(pack)
        manifest = {
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "alembic_revision": _psql(dsn, "select version_num from alembic_version"),
            "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
            "folders": folders,
            "documents_from_blobs": blob_copies,
            "counts": {t: int(_psql(dsn, f"select count(*) from {t}")) for t in COUNTS},
        }
        (pack / "manifest.json").write_text(json.dumps(manifest, indent=2))
        with tarfile.open(out, "w:gz") as tar:
            tar.add(pack, arcname="demo-pack")
    print(f"ok export: {out} ({out.stat().st_size // 1_000_000} MB), {manifest['counts']}")
    return 0


def _rewrite(text: str, moves: list[tuple[str, str]]) -> str:
    for old, new in moves:
        text = text.replace(old, new)
    return text


def _extract(archive: Path, into: Path) -> Path:
    with tarfile.open(archive) as tar:
        tar.extractall(into, filter="data")  # "data" refuses absolute paths and links leaving the folder
    return into / "demo-pack"


def _launch_home() -> Path:
    """ARP_LAUNCH_HOME as scripts/launch_jupyter.sh reads it: the environment, else backend/.env, else ~/.arp."""
    value = os.environ.get("ARP_LAUNCH_HOME", "")
    env = Path(__file__).resolve().parents[1] / ".env"
    if not value and env.is_file():
        lines = [ln for ln in env.read_text().splitlines() if ln.startswith("ARP_LAUNCH_HOME=")]
        value = lines[-1].split("=", 1)[1].strip("'\"") if lines else ""
    return Path(value).expanduser() if value else Path.home() / ".arp"


def _restore_esef_packages(settings: Settings) -> int:
    """An ESEF document's package was cached outside the packed folders (in the prep machine's cache directory), so its
    stored `local_path` names a file that is not here and a run on that company cannot read it. The blob store holds
    the same zip under its sha256: it is copied to the cache directory the ESEF source reads, and the path pointed there."""
    from sqlalchemy import select, update

    from arp.db import models as m
    from arp.db.session import transaction

    moved = 0
    with transaction(settings.postgres_dsn) as session:
        rows = session.execute(select(m.Document.doc_id, m.Document.content_key, m.Document.local_path).where(
            m.Document.local_path.ilike("%.zip"))).all()
        for doc_id, key, path in rows:
            blob = Path(settings.blob_store_dir) / key[:2] / key
            if Path(path).is_file() or not blob.is_file():
                continue
            dest = Path(settings.cache_dir) / "esef" / f"{key}.zip"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(blob, dest)
            session.execute(update(m.Document).where(m.Document.doc_id == doc_id).values(local_path=str(dest)))
            moved += 1
    return moved


def _index_stale(settings: Settings) -> bool:
    """Brings the document index of the restored documents up to the current chunker (stored vectors are reused where
    the embedded text did not change); prints one `ok|FAIL document index` line. False when indexing raised."""
    from arp.retrieval.content_store_factory import content_store_for
    from arp.retrieval.index import index_rows, stale_rows
    from arp.retrieval.sections import CHUNKER_VERSION

    try:
        rows = stale_rows(settings)
        counts = index_rows(settings, content_store_for(settings), rows, embed=True) if rows else None
    except Exception as exc:  # noqa: BLE001 - any failure (usually the MiniLM model) is one FAIL line; the import goes on
        print(f"FAIL document index: {exc}; run python -m arp documents index --stale once the MiniLM model is available")
        return False
    if counts is None:
        print(f"ok document index: current (chunker {CHUNKER_VERSION})")
        return True
    left_out = f"; {counts.unreadable} unreadable" if counts.unreadable else ""
    print(f"ok document index: {counts.documents} documents brought to chunker {CHUNKER_VERSION} "
          f"({counts.vectors_reused} vectors reused, {counts.vectors_embedded} embedded){left_out}")
    return True


def _store_proxy_statements(settings: Settings) -> int:
    """Proxy Desk shows the filing next to the facts read from it; the pack holds the facts, this repository the filings."""
    files = sorted((REPO_ROOT / "data" / "voting" / "proxy_2026" / "documents").glob("*.htm"))
    blobs = blob_store_for(IndexingConfig.from_settings(settings))
    for file in files:
        raw = file.read_bytes()
        upload_or_fail(blobs, hashlib.sha256(raw).hexdigest(), raw)
    return len(files)


def _link_votes() -> None:
    """Links the pack's N-PX meetings to registry companies; prints one `ok|FAIL vote links` line."""
    link = subprocess.run([sys.executable, "-m", "arp", "stewardship", "link-meetings", "--apply"], capture_output=True, text=True)
    linked = re.match(r"linked (\d+) of", link.stdout)
    if link.returncode == 0 and linked:
        print(f"ok vote links: {linked.group(1)} meetings linked")
    else:
        print(f"FAIL vote links: {(link.stdout + link.stderr).strip().splitlines()[-1:]}")


def import_pack(settings: Settings, archive: Path) -> int:
    dsn = settings.postgres_dsn
    if shutil.which("psql") is None:
        print("FAIL psql: not on PATH (it comes with the Postgres client)")
        return 1
    tables = _psql(dsn, "select count(*) from information_schema.tables where table_schema = 'public'")
    if tables != "0":
        print(f"FAIL database: {tables} tables already in it; import needs a new, empty database")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        pack = _extract(archive, Path(tmp))
        manifest = json.loads((pack / "manifest.json").read_text())
        # longest source first, so a folder inside another one moves with its own target
        moves = sorted(((src, str(Path(getattr(settings, f)).resolve())) for f, src in manifest["folders"].items()),
                       key=lambda m: -len(m[0]))
        sql = pack / "db.sql"
        sql.write_text(_rewrite(sql.read_text(encoding="utf-8"), moves), encoding="utf-8")
        done = subprocess.run(["psql", _libpq(dsn), "-q", "-v", "ON_ERROR_STOP=1", "-f", str(sql)],
                              capture_output=True, text=True)
        if done.returncode:
            print(f"FAIL restore: {done.stderr.strip()[-2000:]}")
            return 1
        print(f"ok restore: database at revision {manifest['alembic_revision']}")
        up = subprocess.run([sys.executable, "-m", "arp", "db", "upgrade"], capture_output=True, text=True)
        print(f"{'ok' if up.returncode == 0 else 'FAIL'} upgrade: {(up.stdout + up.stderr).strip().splitlines()[-1:]}")
        if up.returncode:
            return 1  # the folders below and the observations need the new tables
        # A pack has no live worker: a run exported while it worked would show as running for ever.
        stopped = _psql(dsn, f"with u as (update runs set status = 'failed', error = '{INTERRUPTED}', updated_at = now() "
                             "where status in ('running', 'pending') returning 1) select count(*) from u")
        print(f"ok interrupted runs: {stopped} marked failed")
        _link_votes()
        for field in manifest["folders"]:
            src, dest = pack / "folders" / field, Path(getattr(settings, field))
            for f in src.rglob("*"):
                if f.is_file() and f.suffix.lower() in TEXT_SUFFIXES:
                    f.write_text(_rewrite(f.read_text(encoding="utf-8", errors="surrogateescape"), moves),
                                 encoding="utf-8", errors="surrogateescape")
            shutil.copytree(src, dest, dirs_exist_ok=True)
            print(f"ok folder {field}: {dest}")
        print(f"ok proxy statements: {_store_proxy_statements(settings)} originals in the blob store")
        files = subprocess.run([sys.executable, "-m", "arp", "runs", "import-files", "--runs-dir", str(settings.runs_dir)], capture_output=True, text=True)
        print(f"{'ok' if files.returncode == 0 else 'FAIL'} run files: {(files.stdout + files.stderr).strip().splitlines()[-1:]}")
        policies = subprocess.run([sys.executable, "-m", "arp", "stewardship", "import-files", "--streams-dir", str(settings.stewardship_streams_dir)], capture_output=True, text=True)
        lines = [ln for ln in policies.stdout.splitlines() if ln.startswith("imported")] if policies.returncode == 0 else (policies.stdout + policies.stderr).strip().splitlines()
        print(f"{'ok' if policies.returncode == 0 else 'FAIL'} stewardship files: {lines[-1:]}")
        sync = subprocess.run([sys.executable, "-m", "arp", "db", "exposures", "sync", "--all"], capture_output=True, text=True)
        print(f"{'ok' if sync.returncode == 0 else 'FAIL'} theme exposures: {(sync.stdout + sync.stderr).strip().splitlines()[-1:]}")
        for rel, sha in manifest.get("documents_from_blobs", {}).items():
            dest = Path(settings.documents_dir) / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(settings.blob_store_dir) / sha[:2] / sha, dest)
        if manifest.get("documents_from_blobs"):
            print(f"ok documents from blobs: {len(manifest['documents_from_blobs'])} files")
        if moved := _restore_esef_packages(settings):
            print(f"ok ESEF packages: {moved} copied from the blob store to the cache directory")
        if manifest.get("simulated_observations"):
            print(f"ok simulated observations: {_write_simulated(settings)} written")
        for tarball in sorted(pack.glob("pyodide/*.tar.bz2")):
            home = _launch_home() / "pyodide"
            home.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tarball, home / tarball.name)
            print(f"ok pyodide: {home / tarball.name}")
    vote_cube.screen_data(dsn)  # last, because the linked companies are part of it
    print("ok voting figures: stored for Voting Analytics")
    failed = not _index_stale(settings)
    for table, expected in manifest["counts"].items():
        n = int(_psql(dsn, f"select count(*) from {table}"))
        ok = n == expected and n > 0
        failed |= not ok
        print(f"{'ok' if ok else 'FAIL'} {table}: {n} rows (package: {expected})")
    built = subprocess.run([sys.executable, "-m", "arp", "extract", "presets", "install-builtins"], capture_output=True, text=True)
    if built.returncode == 0:
        print(f"ok builtins: {len(built.stdout.splitlines())} schemas")
    else:
        print(f"FAIL builtins: {(built.stderr.strip().splitlines() or ['no output'])[-1]}")
    return 1 if failed or built.returncode != 0 else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="Pack the configured database and folders.")
    e.add_argument("--out", type=Path, default=Path("demo-pack.tar.gz"))
    e.add_argument("--pyodide", type=Path, help="A Pyodide .tar.bz2 to ship with the package.")
    i = sub.add_parser("import", help="Restore a package into an empty database and the configured folders.")
    i.add_argument("archive", type=Path)
    args = p.parse_args(argv)
    os.environ.setdefault("PGCONNECT_TIMEOUT", "10")
    settings = get_settings()
    return export(settings, args.out, args.pyodide) if args.cmd == "export" else import_pack(settings, args.archive)


if __name__ == "__main__":
    sys.exit(main())
