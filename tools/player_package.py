"""Portable, self-contained Studio player packages."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import tempfile
import zipfile
from pathlib import Path

KIND = "ie2-player-package"
VERSION = 1
ASSETS = ("custom_head_blend", "custom_portrait", "custom_icon", "custom_sprite")
MAX_ASSET = 100 * 1024 * 1024


def _source_path(value: str, root: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


def export_player(item: dict, destination: Path, root: Path) -> None:
    if item.get("kind") != "player":
        raise ValueError("Sélectionne un joueur à exporter.")
    player = copy.deepcopy(item)
    files = {}
    for field in ASSETS:
        if not player.get(field):
            continue
        source = _source_path(player[field], root)
        if not source.is_file():
            raise ValueError(f"Fichier manquant pour {field} : {source}")
        if source.stat().st_size > MAX_ASSET:
            raise ValueError(f"Fichier trop volumineux : {source.name}")
        member = f"assets/{field}{source.suffix.lower()}"
        files[field] = (member, source)
        player[field] = member
    manifest = {"kind": KIND, "version": VERSION, "player": player,
                "assets": {field: member for field, (member, _) in files.items()}}
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".ie2perso", delete=False) as temp:
        staging = Path(temp.name)
    try:
        with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("personnage.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for member, source in files.values():
                archive.write(source, member)
        staging.replace(destination)
    finally:
        staging.unlink(missing_ok=True)


def import_player(package: Path, root: Path) -> dict:
    package = Path(package)
    digest = hashlib.sha256(package.read_bytes()).hexdigest()[:12]
    with zipfile.ZipFile(package) as archive:
        names = set(archive.namelist())
        if "personnage.json" not in names or archive.getinfo("personnage.json").file_size > 1024 * 1024:
            raise ValueError("Fiche de personnage absente ou trop volumineuse.")
        data = json.loads(archive.read("personnage.json"))
        if data.get("kind") != KIND or data.get("version") != VERSION:
            raise ValueError("Format de personnage non pris en charge.")
        player = data.get("player")
        assets = data.get("assets")
        if not isinstance(player, dict) or player.get("kind") != "player" or not isinstance(assets, dict):
            raise ValueError("Fiche de personnage invalide.")
        if set(assets) - set(ASSETS):
            raise ValueError("Le paquet contient un type de fichier inconnu.")
        target = root / "rom" / "projets" / "personnages" / digest
        for field in ASSETS:
            if field not in assets:
                if player.get(field):
                    raise ValueError(f"Fichier {field} absent du paquet.")
                continue
            member = assets[field]
            suffix = Path(member).suffix.lower()
            expected = ".blend" if field == "custom_head_blend" else ".png"
            if member != f"assets/{field}{expected}" or member not in names:
                raise ValueError(f"Fichier {field} invalide dans le paquet.")
            info = archive.getinfo(member)
            if info.file_size > MAX_ASSET or info.compress_size == 0:
                raise ValueError(f"Fichier {field} trop volumineux ou invalide.")
            destination = target / f"{field}{suffix}"
            target.mkdir(parents=True, exist_ok=True)
            if not destination.is_file() or hashlib.sha256(destination.read_bytes()).digest() != hashlib.sha256(archive.read(member)).digest():
                destination.write_bytes(archive.read(member))
            player[field] = str(destination)
        return player
