"""Reject ambiguous batches before convention-based skeleton lookup."""
from pathlib import PurePosixPath

def validate_contexts(jobs, game_archives=()):
    """2026-10-25 agent3: ``game_archives`` lists PSARC paths that belong to the
    installed game. Character variants legitimately combine parts from several
    game PSARCs (sp-common + common), which share one skeleton namespace, so
    those archives collapse into a single 'game' context. Mod containers and
    loose files keep their own contexts and still never mix with game parts
    or with each other.

    2026-10-26 review: the family rule must not fire inside the shared game
    namespace. Shipped game data legitimately splits one three-letter family
    across `actor97/` and `pak68/` (measured: 22 such families in sp-common +
    common, e.g. `afm-brewery-*` in actor97 and `afm-accessibility-*` in pak68).
    Those are unrelated props, not competing rigs, so a whole-PSARC export used
    to be rejected outright with "Ambiguous skeleton context for afm" before a
    single PAK was staged. Duplicate *basenames* stay fatal in every namespace:
    those really do collide in the flat staging folder.
    """
    game = {str(a).casefold() for a in (game_archives or ())}
    names = {}
    families = {}
    for archive, inner, _ in jobs:
        p = PurePosixPath(inner.replace('\\', '/'))
        key = str(archive).casefold() if archive is not None else None
        is_game = key in game
        context = ('game', str(p.parent).casefold()) if is_game else (key, str(p.parent).casefold())
        name = p.name.casefold()
        family = name.split('-', 1)[0]
        if name in names and names[name] != context:
            return 'Ambiguous duplicate PAK basename: ' + p.name + '. Export source folders separately.'
        if not is_game and '-' in name and family in families and families[family] != context:
            return 'Ambiguous skeleton context for ' + family + '. Export each source folder/archive separately.'
        names[name] = context
        families[family] = context
    return None
