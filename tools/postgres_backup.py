"""Standard PostgreSQL backup commands for app-template-derived projects."""
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


def archive_pattern(slug):
    return re.compile(re.escape(slug) + r"_db-[0-9]{8}_[0-9]{6}\.sql\.gz")


def valid_archive(path):
    """Read every gzip byte; require a pg_dump SQL envelope, not just a CRC."""
    header = trailer = copying = False
    with gzip.open(path, "rb") as data:
        for line in data:
            line = line.rstrip(b"\r\n")
            if copying:
                copying = line != b"\\."
                continue
            if trailer and line and not re.fullmatch(rb"\\unrestrict [A-Za-z0-9]+|--", line):
                raise ValueError("trailing content")
            if line == b"-- PostgreSQL database dump":
                header = True
            elif line == b"-- PostgreSQL database dump complete":
                trailer = True
            elif line.startswith(b"COPY ") and line.endswith(b" FROM stdin;"):
                copying = True
            elif line.startswith(b"\\") and not re.fullmatch(
                rb"\\(?:un)?restrict [A-Za-z0-9]+", line
            ):
                raise ValueError("unexpected psql command")
    if not (header and trailer) or copying:
        raise ValueError("not a complete PostgreSQL SQL dump")


def candidates(directory, slug):
    if not directory.is_dir() or directory.is_symlink():
        return []
    return sorted(
        (p for p in directory.iterdir() if archive_pattern(slug).fullmatch(p.name)
         and p.is_file() and not p.is_symlink()), reverse=True,
    )


def choose(directory, slug):
    for candidate in candidates(directory, slug):
        try:
            valid_archive(candidate)
        except (OSError, ValueError, EOFError):
            continue
        return candidate
    raise ValueError("Aucune sauvegarde SQL gzip conforme et valide.")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# Send only the shared, read-only selection logic to Linode. No remote file is created.
def remote_source():
    import inspect

    return (
        "import gzip, hashlib, json, re, shutil, sys\nfrom pathlib import Path\n"
        + "\n".join(inspect.getsource(fn) for fn in
                    (archive_pattern, valid_archive, candidates, choose, sha256))
        + """
try:
    slug = sys.argv[1]
    path = choose(Path("/opt/apps") / slug / "backup", slug)
    print(json.dumps([path.name, sha256(path)]), flush=True)
    with path.open("rb") as source:
        shutil.copyfileobj(source, sys.stdout.buffer)
except (OSError, EOFError, ValueError):
    print("Aucune sauvegarde conforme et lisible, ou transfert interrompu.", file=sys.stderr)
    sys.exit(1)
"""
    )


def private_directory(*, pulling=False):
    directory = Path("backup")
    if not directory.exists():
        directory.mkdir(mode=0o700)
    if directory.is_symlink() or pulling:
        expected = Path.home() / ".local/state/postgres-backup" / os.environ["APP_SLUG"]
        if not directory.is_symlink() or directory.resolve() != expected or expected.resolve() != expected:
            raise ValueError("La récupération exige backup/ relié au stockage privé hors Restic/Syncthing.")
        for parent in (expected, expected.parent):
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
                raise ValueError("Le stockage PostgreSQL privé doit appartenir à l’utilisateur (mode 700).")
        directory = expected
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError("backup/ doit être un répertoire privé appartenant à l’utilisateur.")
    if info.st_mode & 0o077:
        raise ValueError("Protéger d’abord backup/ : chmod 700 backup")
    return directory


def temporary(directory):
    return tempfile.NamedTemporaryFile(dir=directory, prefix=".archive-", delete=False)


def install(temp, destination, allow_identical=False):
    try:
        os.link(temp, destination)
    except FileExistsError:
        if not allow_identical or destination.is_symlink() or not destination.is_file() or (
            destination.stat().st_mode & 0o077
        ) or sha256(temp) != sha256(destination):
            raise ValueError("Un fichier local existe déjà; rien n’a été écrasé.") from None


def pull(slug, directory, marker):
    result = temporary(directory)
    temp = Path(result.name)
    try:
        with result, subprocess.Popen(
            ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
             "-o", "ConnectTimeout=10", "linode", "python3", "-", slug],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        ) as transport:
            transport.stdin.write(remote_source().encode())
            transport.stdin.close()
            header = transport.stdout.readline(1024)
            if not header:
                transport.wait()
                raise ValueError("Linode : aucune archive valide accessible dans backup/.")
            name, digest = json.loads(header)
            if not archive_pattern(slug).fullmatch(name) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("En-tête du transfert invalide.")
            shutil.copyfileobj(transport.stdout, result)
            if transport.wait():
                raise ValueError("Transfert SSH interrompu.")
        if sha256(temp) != digest:
            raise ValueError("L’empreinte SHA-256 du transfert ne correspond pas.")
        valid_archive(temp)
        destination = directory / name
        install(temp, destination, allow_identical=True)
        with temporary(directory) as selection:
            selected = Path(selection.name)
            try:
                selection.write(f"{name}\n{digest}\n".encode())
                selection.flush()
                os.replace(selected, marker)
            finally:
                selected.unlink(missing_ok=True)
        print(f"Sauvegarde récupérée et vérifiée (SHA-256) : {destination}")
    finally:
        temp.unlink(missing_ok=True)


def docker_target(slug, mode, user, database):
    compose = ["docker", "compose", "--env-file", ".env", "--env-file", ".env.local",
               "-f", f"docker-compose.{mode}.yml"]
    container = f"{slug}_db_{mode}"
    cmd = compose + ["ps", "--status", "running", "--quiet", "db"]
    running = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    expected = subprocess.run(
        ["docker", "inspect", "--format", "{{.Id}} {{.Name}}", container],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
    )
    if not re.fullmatch(rb"[0-9a-f]{64}\n?", running.stdout) or (
        expected.stdout.strip().split() != [running.stdout.strip(), ("/" + container).encode()]
    ):
        raise ValueError("Le conteneur PostgreSQL actif ne correspond pas à l’invariant.")
    # -h on a fixed Unix socket overrides inherited remote PGHOST; env overrides
    # PGPORT and other libpq routing settings cannot select a remote server.
    return ["docker", "exec", "-i", container, "env", "-u", "PGSERVICE", "-u", "PGOPTIONS",
            "-u", "PGHOSTADDR"], ["-h", "/var/run/postgresql", "-p", "5432", "-U", user, "-d", database]


def backup(slug, directory, marker, docker, pgargs):
    from datetime import datetime

    name = f"{slug}_db-{datetime.now():%Y%m%d_%H%M%S}.sql.gz"
    output = temporary(directory)
    temp = Path(output.name)
    try:
        with output, subprocess.Popen(
            docker + ["pg_dump"] + pgargs, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as dump:
            with gzip.GzipFile(fileobj=output, mode="wb", filename="") as archive:
                shutil.copyfileobj(dump.stdout, archive)
            if dump.wait():
                raise ValueError("pg_dump a échoué; aucune archive publiée.")
        valid_archive(temp)
        install(temp, directory / name)
        marker.unlink(missing_ok=True)
        print(f"Sauvegarde créée et vérifiée : {directory / name}")
    finally:
        temp.unlink(missing_ok=True)


def restore(slug, directory, marker, docker, pgargs, user, file):
    digest = None
    if file:
        path = Path(file)
    elif marker.exists() or marker.is_symlink():
        info = marker.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
            raise ValueError("Sélection privée invalide.")
        name, digest = marker.read_text().splitlines()
        if not archive_pattern(slug).fullmatch(name):
            raise ValueError("Sélection invalide.")
        path = directory / name
    else:
        path = choose(directory, slug)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid():
        raise ValueError("La restauration exige une archive régulière et privée (chmod 600).")
    if digest and sha256(path) != digest:
        raise ValueError("La sauvegarde récupérée ne correspond plus à son empreinte.")
    valid_archive(path)
    print(f"Sauvegarde sélectionnée : {path}")
    if input("Cette opération remplace le schéma public de développement. Continuer ? [y/N] ").lower() != "y":
        print("Restauration annulée.")
        return
    # Expand the whole archive before launching psql so a decompression failure
    # cannot look like a successful end of input. Use an anonymous private file.
    with tempfile.TemporaryFile(dir=directory) as sql, gzip.open(path, "rb") as archive:
        sql.write(
            f'DROP SCHEMA IF EXISTS public CASCADE;\nCREATE SCHEMA public AUTHORIZATION "{user}";\n'.encode()
        )
        shutil.copyfileobj(archive, sql)
        sql.seek(0)
        client = subprocess.run(
            docker + ["psql", "-X", "-1", "-v", "ON_ERROR_STOP=1"] + pgargs + ["-f", "-"],
            stdin=sql, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if client.returncode:
            raise ValueError("psql a échoué; transaction annulée. Aucun contenu SQL affiché.")
    print("Restauration terminée.")


def main():
    action, *extra = sys.argv[1:]
    mode, slug, user, database = (os.environ[name] for name in
                                  ("APP_ENV", "APP_SLUG", "POSTGRES_USER", "POSTGRES_DB"))
    if not re.fullmatch("[a-z][a-z0-9_]*", slug) or user != f"{slug}_pg_user" or database != f"{slug}_pg_db":
        raise ValueError("Identité PostgreSQL non conforme aux invariants.")
    if mode not in {"dev", "prod"} or os.readlink(".env") != f".env.{mode}":
        raise ValueError("Environnement actif incohérent.")
    if action in {"pull", "restore"} and mode != "dev":
        raise ValueError("Cette commande est réservée au développement.")
    if not ((action in {"pull", "backup"} and not extra) or (action == "restore" and len(extra) <= 1)):
        raise ValueError("Arguments invalides.")
    directory = private_directory(pulling=mode == "dev")
    marker = directory / ".pulled-prod-db"
    fd = os.open(directory / ".postgres-backup.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(fd, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "pull":
            pull(slug, directory, marker)
        else:
            docker, pgargs = docker_target(slug, mode, user, database)
            if action == "backup":
                backup(slug, directory, marker, docker, pgargs)
            else:
                restore(slug, directory, marker, docker, pgargs, user, *extra or [None])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, EOFError, KeyError, subprocess.SubprocessError):
        # Do not return a traceback or foreign error text: SQL/credentials may
        # be embedded in process exceptions. Keep declarations in this file safe.
        error = sys.exc_info()[1]
        if type(error) is ValueError and error.args and isinstance(error.args[0], str) and not isinstance(error, UnicodeError):
            if not error.args[0].startswith(("not a", "unexpected", "trailing", "not enough", "too many")):
                print(error.args[0], file=sys.stderr)
            else:
                print("Archive ou sélection invalide.", file=sys.stderr)
        else:
            print("Échec du contrôle PostgreSQL, du transfert ou du fichier; aucune donnée affichée.", file=sys.stderr)
        sys.exit(1)
