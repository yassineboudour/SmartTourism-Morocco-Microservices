"""Check Git index, refs, commit ranges, and history without exposing personal data."""
from __future__ import annotations

import argparse
import csv
from fnmatch import fnmatchcase
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import subprocess
import unicodedata

# SHA-256 of the historical Git object IDs, for detection after renaming.
BLOCKED = {
    "5b13b3ba6f22b994db24ac261c0800064e5caba6e18bef599cd639fb7faea794",
    "de1580a0aaad4faa2ea21c0d0ebf79eef2e0821c9d601a59412770ab01f76d6f",
    "e929d47d4febe8acdb47efe3393bbfb04bd3fabd0e78efe6e4daa40b633c0f4a",
}

BLOCKED_FILENAMES = {
    "guides_clean.csv",
    "annuaire-des-guides-touristiques-ministere-du-tourisme.csv",
}

BLOCKED_NAME_PATTERNS = (
    "*guides-touristiques*.csv",
    "*guides_touristiques*.csv",
    "*guides-touristiques*.tsv",
    "*guides_touristiques*.tsv",
    "guides_clean*.csv",
    "guides_clean*.tsv",
    "*guides_nominatif*.csv",
    "*guides-nominatif*.csv",
)

BLOCKED_EXTENSIONS = {
    ".pem",
    ".key",
    ".p12",
    ".keystore",
    ".jks",
    ".dump",
    ".backup",
}

BLOCKED_COMPOUND_SUFFIXES = (".sql.gz",)

TABULAR_EXTENSIONS = {".csv", ".tsv"}

ZERO_OID = "0" * 40

NOMINATIVE_HEADER_PAIRS = (
    frozenset({"nom", "prenom"}),
    frozenset({"last_name", "first_name"}),
    frozenset({"surname", "given_name"}),
    frozenset({"family_name", "first_name"}),
    frozenset({"nom_de_famille", "prenom"}),
)

FULL_NAME_HEADERS = frozenset({"nom_complet", "full_name"})
GUIDE_CONTEXT_HEADERS = frozenset({
    "categorie",
    "category",
    "langue_de_travail",
    "working_language",
    "guide",
    "guides",
})


def _oid_bytes(object_id: bytes | str) -> bytes:
    if isinstance(object_id, bytes):
        return object_id
    return object_id.encode("ascii", errors="surrogateescape")


def blocked(path: str, object_id: bytes | str) -> bool:
    """Return True if path or Git object ID matches a blocked sensitive artifact."""
    name = PurePosixPath(path).name.casefold()
    oid = _oid_bytes(object_id)

    if name in BLOCKED_FILENAMES:
        return True
    if any(fnmatchcase(name, pattern) for pattern in BLOCKED_NAME_PATTERNS):
        return True
    if name.startswith(".env") and name != ".env.example":
        return True
    if PurePosixPath(name).suffix in BLOCKED_EXTENSIONS:
        return True
    if any(name.endswith(suffix) for suffix in BLOCKED_COMPOUND_SUFFIXES):
        return True
    return sha256(oid).hexdigest() in BLOCKED


def normalize_header_token(token: str) -> str:
    """Normalize a column header token for accent/case/separator-insensitive matching."""
    cleaned = token.replace("\x00", "")
    decomposed = unicodedata.normalize("NFKD", cleaned)
    ascii_folded = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    lowered = ascii_folded.casefold()
    return re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")


def _decode_head(raw_head: bytes) -> str:
    if raw_head.startswith((b"\xff\xfe", b"\xfe\xff")):
        data = raw_head
        if len(data) % 2 == 1:
            data = data[:-1]
        return data.decode("utf-16", errors="ignore")
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw_head.decode(encoding)
        except UnicodeDecodeError:
            continue
    return ""


def header_contains_nominative_pii(raw_head: bytes) -> bool:
    """Detect nominative column pairs in the first non-empty line of a CSV/TSV blob."""
    if not raw_head:
        return False
    text = _decode_head(raw_head)
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    if not first_line:
        return False

    if "\t" in first_line:
        delimiter = "\t"
    elif ";" in first_line and "," not in first_line:
        delimiter = ";"
    else:
        delimiter = ","

    try:
        parsed = next(csv.reader([first_line], delimiter=delimiter), [])
    except csv.Error:
        return False

    columns = {normalize_header_token(col) for col in parsed if col}
    columns.discard("")
    if any(pair.issubset(columns) for pair in NOMINATIVE_HEADER_PAIRS):
        return True
    return bool((FULL_NAME_HEADERS & columns) and (GUIDE_CONTEXT_HEADERS & columns))


def read_blob_head(object_id: str, repo: Path = Path("."), max_bytes: int = 4096) -> bytes:
    """Read at most max_bytes from a Git blob without loading personal records."""
    proc = subprocess.Popen(
        ["git", "-C", str(repo), "cat-file", "blob", object_id],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        assert proc.stdout is not None
        data = proc.stdout.read(max_bytes)
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.poll() is None:
            proc.kill()
        proc.wait()
    return data


def is_tabular_path(path: str) -> bool:
    return PurePosixPath(path).suffix.casefold() in TABULAR_EXTENSIONS


def inspect_entry(
    path: str,
    object_id: bytes | str,
    repo: Path = Path("."),
    cache: dict[str, bool] | None = None,
) -> str | None:
    """Inspect a Git tree/index entry and return a generic non-PII reason or None."""
    if blocked(path, object_id):
        return "path_or_hash"
    if not is_tabular_path(path):
        return None

    oid_str = _oid_bytes(object_id).decode("ascii", errors="ignore")
    if not oid_str or oid_str == ZERO_OID:
        return None

    if cache is not None and oid_str in cache:
        return "nominative_csv_header" if cache[oid_str] else None

    is_nominative = header_contains_nominative_pii(read_blob_head(oid_str, repo=repo))
    if cache is not None:
        cache[oid_str] = is_nominative
    return "nominative_csv_header" if is_nominative else None


def _parse_ls_entries(output: bytes) -> list[tuple[str, bytes, str]]:
    """Parse output of git ls-files --stage -z or git ls-tree -r -z."""
    entries: list[tuple[str, bytes, str]] = []
    for record in output.split(b"\0"):
        if not record:
            continue
        metadata, raw_path = record.split(b"\t", 1)
        parts = metadata.split()
        if len(parts) < 2:
            continue
        mode = parts[0].decode("ascii", errors="ignore")
        if mode in {"040000", "160000"}:
            continue
        # ls-tree format: "<mode> <type> <oid>"; ls-files --stage: "<mode> <oid> <stage>"
        if parts[1] == b"blob" and len(parts) >= 3:
            oid = parts[2]
        elif parts[1] in {b"tree", b"commit"}:
            continue
        else:
            oid = parts[1]
        entries.append((mode, oid, raw_path.decode(errors="surrogateescape")))
    return entries


def check_index(repo: Path) -> int:
    output = subprocess.check_output(["git", "-C", str(repo), "ls-files", "--stage", "-z"])
    cache: dict[str, bool] = {}
    for _, oid, path in _parse_ls_entries(output):
        reason = inspect_entry(path, oid, repo=repo, cache=cache)
        if reason is not None:
            raise SystemExit("Fichier confidentiel interdit dans Git")
    return 0


def _check_tree(repo: Path, ref: str, header_cache: dict[str, bool], pair_cache: dict[tuple[bytes, str], str | None] | None = None) -> tuple[int, set[str], dict[str, int]]:
    output = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-r", "-z", ref])
    violations = 0
    flagged_oids: set[str] = set()
    reasons: dict[str, int] = {}
    for _, oid, path in _parse_ls_entries(output):
        if pair_cache is not None:
            key = (oid, path)
            if key in pair_cache:
                reason = pair_cache[key]
            else:
                reason = inspect_entry(path, oid, repo=repo, cache=header_cache)
                pair_cache[key] = reason
        else:
            reason = inspect_entry(path, oid, repo=repo, cache=header_cache)
        if reason is not None:
            violations += 1
            flagged_oids.add(oid.decode("ascii", errors="ignore"))
            reasons[reason] = reasons.get(reason, 0) + 1
    return violations, flagged_oids, reasons


def check_ref(repo: Path, ref: str) -> int:
    header_cache: dict[str, bool] = {}
    violations, flagged_oids, reasons = _check_tree(repo, ref, header_cache)
    if violations:
        print(
            f"Fichiers confidentiels détectés dans la référence {ref}: "
            f"{violations} entrée(s), {len(flagged_oids)} blob(s) distinct(s) "
            f"({', '.join(f'{k}={v}' for k, v in sorted(reasons.items()))})."
        )
        return 1
    print(f"Aucun fichier confidentiel détecté dans la référence {ref}.")
    return 0


def _iter_diff_tree_entries(output: bytes) -> list[tuple[bytes, str]]:
    """Parse git diff-tree --no-commit-id --raw -r -z --root output, skipping deletions."""
    tokens = output.split(b"\0")
    entries: list[tuple[bytes, str]] = []
    idx = 0
    while idx < len(tokens):
        meta = tokens[idx]
        idx += 1
        if not meta:
            continue
        if not meta.startswith(b":"):
            continue
        parts = meta[1:].split()
        if len(parts) < 5:
            continue
        new_mode = parts[1].decode("ascii", errors="ignore")
        new_oid = parts[3]
        status = parts[4].decode("ascii", errors="ignore")
        if status.startswith(("R", "C")):
            if idx + 1 >= len(tokens):
                break
            dest_path = tokens[idx + 1].decode(errors="surrogateescape")
            idx += 2
        else:
            if idx >= len(tokens):
                break
            dest_path = tokens[idx].decode(errors="surrogateescape")
            idx += 1

        if status.startswith("D"):
            continue
        if new_mode in {"040000", "160000", "000000"}:
            continue
        if new_oid.decode("ascii", errors="ignore") == ZERO_OID:
            continue
        entries.append((new_oid, dest_path))
    return entries


def check_commit_range(repo: Path, commit_range: str) -> int:
    commits = subprocess.check_output(
        ["git", "-C", str(repo), "rev-list", commit_range],
        text=True,
    ).splitlines()
    header_cache: dict[str, bool] = {}
    impacted_commits = 0
    flagged_oids: set[str] = set()
    reasons: dict[str, int] = {}

    for commit in commits:
        raw = subprocess.check_output([
            "git", "-C", str(repo), "diff-tree", "--no-commit-id", "--raw", "-r", "-z", "--root", commit
        ])
        commit_hit = False
        for oid, path in _iter_diff_tree_entries(raw):
            reason = inspect_entry(path, oid, repo=repo, cache=header_cache)
            if reason is not None:
                commit_hit = True
                flagged_oids.add(oid.decode("ascii", errors="ignore"))
                reasons[reason] = reasons.get(reason, 0) + 1
        if commit_hit:
            impacted_commits += 1

    if impacted_commits:
        print(
            f"Fichiers confidentiels détectés dans la plage {commit_range}: "
            f"{impacted_commits}/{len(commits)} commit(s) impacté(s), "
            f"{len(flagged_oids)} blob(s) distinct(s) "
            f"({', '.join(f'{k}={v}' for k, v in sorted(reasons.items()))})."
        )
        return 1
    print(f"Aucun fichier confidentiel détecté dans la plage {commit_range} ({len(commits)} commit(s)).")
    return 0


def audit_history(repo: Path) -> int:
    header_cache: dict[str, bool] = {}
    pair_cache: dict[tuple[bytes, str], str | None] = {}

    raw_refs = subprocess.check_output(
        [
            "git", "-C", str(repo), "for-each-ref",
            "--format=%(refname:short)\t%(symref)",
            "refs/heads", "refs/remotes", "refs/tags",
        ],
        text=True,
    ).splitlines()

    exposed_refs: list[str] = []
    all_flagged_oids: set[str] = set()
    ref_count = 0

    for line in raw_refs:
        if not line:
            continue
        ref_name, _, symref = line.partition("\t")
        if symref:
            continue
        verify = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{ref_name}^{{commit}}"],
            capture_output=True,
            text=True,
        )
        if verify.returncode != 0:
            continue
        ref_count += 1
        violations, oids, _ = _check_tree(repo, ref_name, header_cache, pair_cache)
        if violations:
            exposed_refs.append(ref_name)
            all_flagged_oids.update(oids)

    commits = subprocess.check_output(
        ["git", "-C", str(repo), "rev-list", "--all"],
        text=True,
    ).splitlines()
    impacted_commits = 0
    for commit in commits:
        violations, oids, _ = _check_tree(repo, commit, header_cache, pair_cache)
        if violations:
            impacted_commits += 1
            all_flagged_oids.update(oids)

    print("=== AUDIT HISTORIQUE CONFIDENTIALITÉ ===")
    print(f"Références inspectées : {ref_count}")
    print(f"Références exposées en tête : {len(exposed_refs)}")
    if exposed_refs:
        print(f"Noms des références exposées : {', '.join(exposed_refs)}")
    print(f"Commits inspectés : {len(commits)}")
    print(f"Commits impactés : {impacted_commits}")
    print(f"Blobs bloqués distincts : {len(all_flagged_oids)}")

    if exposed_refs or impacted_commits or all_flagged_oids:
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Vérifie l'absence de fichiers confidentiels dans Git sans exposer de données personnelles."
    )
    parser.add_argument("--repo", default=".", help="Chemin du dépôt Git à inspecter.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ref", help="Inspecte tous les blobs de l'arbre d'une référence Git.")
    mode.add_argument("--commit-range", help="Inspecte les fichiers ajoutés/modifiés sur une plage Git (ex: BASE..HEAD).")
    mode.add_argument("--audit-history", action="store_true", help="Audite toutes les branches, tags et commits atteignables.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo = Path(args.repo)
    if args.ref:
        return check_ref(repo, args.ref)
    if args.commit_range:
        return check_commit_range(repo, args.commit_range)
    if args.audit_history:
        return audit_history(repo)
    return check_index(repo)


if __name__ == "__main__":
    raise SystemExit(main())
