# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Installe les skills officiels de Liora dans Claude Code, depuis la passerelle.

Fonctionne sur macOS, Windows et Linux. Lancement :

    uv run scripts/install_skills.py            installe, ou met à jour
    uv run scripts/install_skills.py --check    compare avec la version officielle, ne change rien
    uv run scripts/install_skills.py --new-key  redemande la clé (expirée ou remplacée)

Chaque fichier est contrôlé avec son empreinte git avant l'installation : un skill est
installé en entier ou pas du tout. Un dossier que ce script n'a pas créé n'est jamais
remplacé. Une copie modifiée à la main est sauvegardée avant la mise à jour.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from setup import CONFIG_FILE, SKILLS_SERVER as NAME, ask, claude, claude_bin, fail, say, step

MANIFEST = ".liora-install.json"
IGNORED = {"__pycache__", ".DS_Store", MANIFEST}
WINDOWS_RESERVED = re.compile(r'[<>:"\\|?*\x00-\x1f]|[. ]$')


# ── Emplacements ──────────────────────────────────────────────────────────────
def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def saved_key() -> str:
    """Relit la clé déjà enregistrée par Claude Code. Elle n'est jamais affichée."""
    custom = os.environ.get("CLAUDE_CONFIG_DIR")
    path = (Path(custom) if custom else Path.home()) / ".claude.json"
    try:
        headers = json.loads(path.read_text(encoding="utf-8"))["mcpServers"][NAME]["headers"]
        return headers["x-litellm-api-key"].removeprefix("Bearer ").strip()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


# ── Config ────────────────────────────────────────────────────────────────────
def load_config(check_only: bool) -> tuple[str, str]:
    """Renvoie l'adresse de la passerelle et le nom du serveur de skills."""
    step("Configuration de la passerelle")
    cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
    gateway = cfg.get("gateway_url", "")
    servers = cfg.setdefault("servers", [])
    entry = next((s for s in servers if s.get("name") == NAME), None)
    if gateway and entry:
        say(f"Configuration trouvée : {CONFIG_FILE}")
        return gateway.rstrip("/"), entry["gateway_server"]
    if check_only:
        fail("Les skills ne sont pas encore configurés. Lance le script sans --check.")
    say("Valeurs à recopier depuis la page interne « Liora MCP ».")
    if not gateway:
        gateway = ask("Adresse de la passerelle (ex. https://ai-gateway.exemple.tech) :", "https://").rstrip("/")
        if not gateway.startswith("https://") or gateway == "https:":
            fail("L'adresse doit commencer par https://")
    server = ask("Nom du serveur des skills sur la passerelle :")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", server):
        fail("Nom de serveur invalide.")
    cfg["gateway_url"] = gateway
    servers.append({"name": NAME, "gateway_server": server, "description": "Skills officiels (lecture seule)"})
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        CONFIG_FILE.chmod(0o600)
    except OSError:
        pass
    say(f"Configuration enregistrée dans {CONFIG_FILE}")
    return gateway, server


# ── Passerelle (protocole MCP en HTTP) ────────────────────────────────────────
class Gateway:
    def __init__(self, url: str, server: str, key: str) -> None:
        self.url, self._key = f"{url}/mcp/{server}", key
        names = [t["name"] for t in self._call("tools/list", {}).get("tools", [])]
        self.list_tool = next((n for n in names if n.endswith("list_skill_files")), "")
        self.read_tool = next((n for n in names if n.endswith("get_skill_file")), "")
        if not (self.list_tool and self.read_tool):
            fail("La clé n'ouvre pas les skills. Les droits viennent de la clé ET de ton équipe : "
                 "demande à l'admin de la passerelle d'autoriser le serveur des skills pour les deux.")

    def _call(self, method: str, params: dict) -> dict:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        headers = {"x-litellm-api-key": f"Bearer {self._key}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        error = ""
        for attempt in range(3):
            if attempt:
                time.sleep(2 * attempt)
            try:
                req = urllib.request.Request(self.url, data=body, headers=headers)
                with urllib.request.urlopen(req, timeout=60) as resp:
                    raw = resp.read().decode("utf-8")
                if not raw.lstrip().startswith("{"):  # flux SSE : la réponse est sur une ligne « data: »
                    raw = next(l[5:] for l in raw.split("\n") if l.startswith("data:") and '"id"' in l)
                msg = json.loads(raw)
                if "result" in msg and not msg["result"].get("isError"):
                    return msg["result"]
                error = "la passerelle a renvoyé une erreur"
            except urllib.error.HTTPError as err:
                if err.code in (401, 403):
                    fail(f"La passerelle a refusé la clé (code {err.code}). Elle est mal copiée, expirée ou "
                         "sans droit sur les skills. Relance avec --new-key.")
                error = f"code {err.code}"
            except (OSError, ValueError, StopIteration) as err:
                error = type(err).__name__
        fail(f"La passerelle ne répond pas correctement ({error}). Vérifie ta connexion, puis relance.")

    def _tool(self, name: str, arguments: dict) -> str:
        content = self._call("tools/call", {"name": name, "arguments": arguments}).get("content", [])
        return "".join(c.get("text", "") for c in content)

    def skills(self) -> dict[str, dict[str, dict]]:
        """Renvoie {skill: {chemin relatif: {sha, exec}}} d'après la version officielle."""
        try:
            data = json.loads(self._tool(self.list_tool, {"recursive": "1"}))
            tree, truncated = data["tree"], data.get("truncated")
        except (ValueError, KeyError, TypeError):
            fail("Liste des skills illisible. Le serveur ne lit peut-être plus le dépôt : préviens l'admin.")
        if truncated:
            fail("La liste des fichiers est incomplète : rien n'a été installé.")
        found: dict[str, dict[str, dict]] = {}
        for item in tree:
            parts = PurePosixPath(item["path"]).parts
            if item["type"] == "tree" or len(parts) < 3 or parts[0] != "skills":
                continue
            if item["mode"] not in ("100644", "100755") or any(
                p in ("..", MANIFEST) or WINDOWS_RESERVED.search(p) for p in parts
            ):
                fail(f"Fichier refusé par sécurité : {item['path']!r}. Rien n'a été installé.")
            found.setdefault(parts[1], {})["/".join(parts[2:])] = {
                "sha": item["sha"], "exec": item["mode"] == "100755"}
        found = {k: v for k, v in found.items() if "SKILL.md" in v}
        if not found:
            fail("Aucun skill trouvé sur la passerelle.")
        return found

    def read(self, sha: str) -> bytes:
        data = self._tool(self.read_tool, {"file_sha": sha}).encode("utf-8")
        if git_sha(data) != sha:
            fail("Un fichier est arrivé incomplet ou modifié : rien n'a été installé. Relance le script.")
        return data


def git_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


# ── Installation ──────────────────────────────────────────────────────────────
def local_files(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): git_sha(p.read_bytes()) for p in sorted(folder.rglob("*"))
            if p.is_file() and not IGNORED.intersection(p.relative_to(folder).parts)}


def installed_files(folder: Path) -> dict[str, str] | None:
    """Fichiers posés par ce script, ou None si le dossier vient d'ailleurs."""
    if folder.is_symlink():
        return None
    try:
        return json.loads((folder / MANIFEST).read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def sync(gateway: Gateway, skill: str, wanted: dict[str, dict], root: Path, check_only: bool) -> str:
    """Renvoie « ok », « absent », « ancien » ou « autre »."""
    target = root / skill
    official = {path: f["sha"] for path, f in wanted.items()}
    exists = target.exists() or target.is_symlink()
    before = installed_files(target) if exists else {}
    if before is None:
        say(f"⚠ {skill} : un dossier existe déjà et ne vient pas de ce script. Je n'y touche pas : {target}")
        return "autre"
    current = local_files(target) if exists else {}
    if exists and current == official:
        say(f"✔ {skill} : à jour ({len(official)} fichiers)")
        return "ok"
    if check_only:
        say(f"• {skill} : " + ("différent de la version officielle" if exists else "pas installé"))
        return "ancien" if exists else "absent"

    root.mkdir(parents=True, exist_ok=True)
    # Hors du dossier des skills, pour que Claude Code ne lise jamais une copie incomplète.
    work = Path(tempfile.mkdtemp(prefix=".liora-skills-", dir=root.resolve().parent))
    try:
        new = work / "new"
        with ThreadPoolExecutor(8) as pool:
            contents = dict(zip(official, pool.map(gateway.read, official.values())))
        for path, data in contents.items():
            dest = new / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            if wanted[path]["exec"]:
                dest.chmod(0o755)
        if local_files(new) != official:
            fail("La copie locale ne correspond pas à la version officielle : rien n'a été installé.")
        (new / MANIFEST).write_text(json.dumps({"skill": skill, "files": official}, indent=1), encoding="utf-8")
        if exists:
            if current != before:
                backup = CONFIG_FILE.parent / "backups" / f"{skill}-{time.strftime('%Y%m%d-%H%M%S')}"
                shutil.copytree(target, backup, symlinks=True)
                say(f"Tu avais modifié {skill} : ta version est gardée dans {backup}")
            target.rename(work / "old")
        try:
            new.rename(target)
        except OSError:
            if exists:
                (work / "old").rename(target)
            raise
    except OSError as err:
        fail(f"Écriture impossible ({err.strerror or type(err).__name__}). Ferme Claude Code, puis relance.")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    say(f"✔ {skill} : {'mis à jour' if exists else 'installé'} ({len(official)} fichiers vérifiés)")
    return "ok"


def main() -> None:
    parser = argparse.ArgumentParser(description="Installe les skills officiels de Liora dans Claude Code.")
    parser.add_argument("--check", action="store_true", help="compare avec la version officielle, ne change rien")
    parser.add_argument("--new-key", action="store_true", help="redemande la clé")
    args = parser.parse_args()

    step("Vérification des prérequis")
    claude_bin()
    say("Claude Code : OK")
    url, server = load_config(args.check)

    step("Clé d'accès")
    key = "" if args.new_key else saved_key()
    is_new = not key
    if key:
        say("Clé déjà enregistrée : je la réutilise.")
    elif args.check:
        fail("Pas de clé enregistrée. Lance le script sans --check.")
    else:
        say("Ouverture de la page des clés. Réglages à choisir : README, « Installer les skills ».")
        webbrowser.open(f"{url}/ui/api-keys")
        time.sleep(2)
        key = ask("Colle ici ta clé des skills (elle commence par sk-). Elle ne sera affichée nulle part.", hidden=True)
        if not key.startswith("sk-"):
            fail("La valeur collée ne ressemble pas à une clé (elle doit commencer par sk-).")
    gateway = Gateway(url, server, key)
    say("La clé ouvre bien les skills")

    if is_new:
        claude("mcp", "remove", NAME, "-s", "user", quiet=True)
        res = claude("mcp", "add", "--transport", "http", "--scope", "user", NAME, gateway.url,
                     "--header", f"x-litellm-api-key: Bearer {key}", quiet=True)
        if res.returncode != 0:
            fail("Claude Code a refusé d'enregistrer la clé. Vérifie qu'il est à jour, puis relance.")

    step("Comparaison avec la version officielle" if args.check else "Installation des skills")
    root = claude_dir() / "skills"
    states = [sync(gateway, name, files, root, args.check) for name, files in sorted(gateway.skills().items())]

    step("Terminé")
    if "autre" in states:
        say("Pour utiliser la version officielle, déplace d'abord ton dossier ailleurs, puis relance.")
    if args.check:
        sys.exit(0 if all(s == "ok" for s in states) else 1)
    if "ok" in states:
        say("Ouvre une NOUVELLE session Claude Code et tape « / » : tes skills sont dans la liste.")
    if "autre" in states:
        sys.exit(1)


if __name__ == "__main__":
    main()
