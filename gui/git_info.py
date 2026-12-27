"""
Nom du fichier : git_info.py

Dépendances : Aucune

Description :
Branche Git du dossier d'un plugin, lue dans .git/HEAD : aucune commande git n'est lancée et
rien n'est écrit. Sert à expliquer un plugin préparé dont les fichiers de langue ont disparu.

Usage CLI :
    Non pourvu

Date : 2026-12-27
GitHub : https://github.com/Gotcha26/Adobe_Lightroom_Translation_Plugins_Kit
Auteur : Julien Moreau https://julien-moreau.fr contact@julien-moreau.fr

"""

from pathlib import Path
from typing import Optional

_BRANCH_PREFIX = "ref: refs/heads/"


def current_branch(path: str) -> Optional[str]:
    """Branche du dépôt qui contient path ; None hors dépôt, HEAD détachée ou données illisibles."""
    try:
        start = Path(path).resolve()
        for folder in (start, *start.parents):
            git = folder / ".git"
            if git.is_file():
                # Worktree lié ou sous-module : « gitdir: <dossier> », relatif au fichier .git
                text = git.read_text(encoding="utf-8").strip()
                if not text.startswith("gitdir:"):
                    return None
                git = folder / text[len("gitdir:"):].strip()
            elif not git.is_dir():
                continue
            head = (git / "HEAD").read_text(encoding="utf-8").strip()
            return head[len(_BRANCH_PREFIX):] or None if head.startswith(_BRANCH_PREFIX) else None
    except (OSError, ValueError):
        return None
    return None
