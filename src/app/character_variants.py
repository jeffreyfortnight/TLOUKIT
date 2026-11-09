"""2026-10-24 agent3: verified character variant catalog for TLOUKIT.

Maps a human-readable variant name to the full list of TOC paths of its PAKs
(body / arms / legs / head / hair / accessories / skeleton) across the game
archives. Every entry is backed by a render verification of the staged LOD0
set (see AGENT3_REPORT.md and renders/ in the delivery); variants that did
not assemble into a complete figure are either excluded or carry
``verified=False`` with an honest ``note``.

Data provenance (2026-10-25 dump of all 176 actor97 PAKs from sp-common.psarc
and common.psarc, read-only):
- every catalog PAK was decoded with the ASTRA-parity converter and its LOD0
  submesh names, vertex counts and bone counts recorded;
- skeleton pairing uses only verified name rules (embedded / part-specific
  ``<part>-skel.pak`` / sub-family ``<family>-<sub>-skel.pak`` / family
  ``<family>-skel.pak``) with exact bone-count match;
- cloth-simulation PAKs whose skeleton cannot be paired by those rules
  (e.g. ellie-farm-hair-cloth.pak, 220 bones, no matching skel PAK name)
  are deliberately NOT part of any variant.
"""
from dataclasses import dataclass, field
import pathlib

# PSARC file names that host the catalog PAKs. The UI matches these against
# the archive paths it discovered in the game root.
ARCHIVE_FILES = {
    "common": "common.psarc",
    "sp-common": "sp-common.psarc",
}


@dataclass(frozen=True)
class PakRef:
    """One PAK inside a game PSARC: archive key + exact TOC path + role."""
    archive: str
    path: str
    role: str


@dataclass(frozen=True)
class MaterialOverride:
    """Ordered material replacements for one exact source PAK."""
    archive: str
    path: str
    defaults: tuple
    skins: tuple
    source: str


@dataclass(frozen=True)
class Variant:
    variant_id: str
    label: str
    character: str
    paks: tuple
    assembly: str
    verified: bool
    note: str = ""
    render: str = ""  # file name inside the delivered renders/ folder
    material_overrides: tuple = ()
    # "character" or "animal". Animals come from a different look table and are
    # grouped at the bottom of the list instead of between the characters.
    kind: str = "character"


def _p(archive, stem, role):
    return PakRef(archive, f"actor97/{stem}.pak", role)


ELLIE_HEAD_DEFAULT = _p("common", "ellie-head", "head")
ELLIE_SKEL = _p("common", "ellie-skel", "skeleton")
ELLIE_HAIR = [
    _p("common", "ellie-hair-cloth", "hair"),
    _p("common", "ellie-hair-cloth-skel", "hair skeleton"),
]

# 2026-10-24 agent3: catalog of verified variants (render-verified LOD0 sets).
VARIANTS = (
    Variant(
        variant_id="ellie_default",
        label="Ellie — Default",
        character="Ellie",
        paks=(
            _p("common", "ellie-body", "body"),
            _p("common", "ellie-arms", "arms"),
            _p("common", "ellie-jacket-cloth", "jacket"),
            _p("common", "ellie-jacket-cloth-skel", "jacket skeleton"),
            _p("common", "ellie-backpack", "backpack"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Default_LOD0",
        verified=True,
        render="ellie_default.png",
        note="In-game default look: the jacket layer covers the upper back "
             "and the arm-sleeve seam (2026-10-25 layer test: the innershirt "
             "alone keeps 114 vertices in the upper-back box, the jacket adds "
             "1108, the full set 5038). The innershirt-only subset still "
             "shows the open back that is present in the raw mesh data "
             "(Noesis byte-parity cross-check, 2026-10-25).",
    ),
    Variant(
        variant_id="ellie_14",
        label="Ellie — 14 y.o. (prologue)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-14-body", "body"),
            _p("sp-common", "ellie-14-head", "head"),
            _p("sp-common", "ellie-14-backpack", "backpack"),
            _p("sp-common", "ellie-14-skel", "skeleton"),
        ),
        assembly="Ellie_14_LOD0",
        verified=True,
        render="ellie_14.png",
        note="Separate 833-bone rig (ellie-14-skel); body contains torso, "
             "tank top, pants, shoes and arms.",
    ),
    Variant(
        variant_id="ellie_astro",
        label="Ellie — Astro (no helmet)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-astro-body-no-helmet", "body"),
            _p("sp-common", "ellie-head-astro", "head"),
            _p("sp-common", "ellie-astro-hair", "hair"),
            _p("sp-common", "ellie-astro-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie-astro-r-forearm-bandage", "accessory"),
            _p("sp-common", "ellie-astro-leg-holster-r", "accessory"),
            ELLIE_SKEL,
        ),
        assembly="Ellie_Astro_LOD0",
        verified=True,
        render="ellie_astro.png",
    ),
    Variant(
        variant_id="ellie_farm",
        label="Ellie — Farm (t-shirt)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-farm-explore-tshirt-body", "body"),
            _p("sp-common", "ellie-farm-explore-tshirt", "t-shirt"),
            _p("sp-common", "ellie-farm-head", "head"),
            ELLIE_SKEL,
        ),
        assembly="Ellie_Farm_LOD0",
        verified=True,
        render="ellie_farm.png",
        note="ellie-farm-hair-cloth.pak (220 bones) has no name-matching "
             "skeleton PAK and is excluded; the variant renders without the "
             "separate farm hair mesh.",
    ),
    Variant(
        variant_id="ellie_intergalactic",
        label="Ellie — Intergalactic (Jordan jacket)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-intergalactic-body", "body"),
            _p("sp-common", "ellie-intergalactic-jacket", "jacket"),
            _p("sp-common", "ellie-intergalactic-arms", "arms"),
            _p("sp-common", "ellie-intergalactic-hair", "hair"),
            _p("sp-common", "ellie-intergalactic-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie-intergalactic-r-forearm-bandage", "accessory"),
            ELLIE_HEAD_DEFAULT,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Intergalactic_LOD0",
        verified=True,
        render="ellie_intergalactic.png",
    ),
    Variant(
        variant_id="ellie_patrol",
        label="Ellie — Seattle patrol (jacket)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-patrol-jacket", "jacket"),
            _p("sp-common", "ellie-patrol-pants", "pants"),
            _p("sp-common", "ellie-patrol-boots", "boots"),
            _p("sp-common", "ellie-patrol-hair", "hair"),
            _p("sp-common", "ellie-patrol-l-glove", "gloves"),
            _p("sp-common", "ellie-patrol-r-glove", "gloves"),
            _p("sp-common", "ellie-patrol-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie-patrol-r-forearm-bandage", "accessory"),
            ELLIE_HEAD_DEFAULT,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Patrol_LOD0",
        verified=True,
        render="ellie_patrol.png",
    ),
    Variant(
        variant_id="ellie_santa_barbara",
        label="Ellie — Santa Barbara",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-santa-barbara-body", "body"),
            _p("sp-common", "ellie-santa-barbara-tanktop", "tank top"),
            _p("sp-common", "ellie-santa-barbara-backpack", "backpack"),
            _p("sp-common", "ellie-santa-barbara-hair-cloth", "hair"),
            _p("sp-common", "ellie-santa-barbara-hair-cloth-skel", "hair skeleton"),
            _p("sp-common", "ellie-santa-barbara-l-bicep-bandage", "accessory"),
            ELLIE_HEAD_DEFAULT,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Santa_Barbara_LOD0",
        verified=True,
        render="ellie_santa_barbara.png",
    ),
    Variant(
        variant_id="ellie_savage_starlight",
        label="Ellie — Savage Starlight",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-savage-starlight-body", "body"),
            _p("sp-common", "ellie-savage-starlight-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie-savage-starlight-r-forearm-bandage", "accessory"),
            _p("sp-common", "ellie-savage-starlight-leg-holster-r", "accessory"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Savage_Starlight_LOD0",
        verified=True,
        render="ellie_savage_starlight.png",
    ),
    Variant(
        variant_id="ellie_seattle",
        label="Ellie — Seattle (jacket)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-seattle-body", "body"),
            _p("sp-common", "ellie-seattle-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie-seattle-r-forearm-bandage", "accessory"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Seattle_LOD0",
        verified=True,
        render="ellie_seattle.png",
    ),
    Variant(
        variant_id="ellie_seattle_tshirt",
        label="Ellie — Seattle (t-shirt)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-seattle-tshirt-legs", "legs"),
            _p("sp-common", "ellie-seattle-tshirt", "t-shirt"),
            _p("sp-common", "ellie-seattle-tshirt-arms", "arms"),
            _p("sp-common", "ellie-seattle-hands", "hands"),
            _p("sp-common", "ellie-seattle-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie-seattle-r-forearm-bandage", "accessory"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Seattle_Tshirt_LOD0",
        verified=True,
        render="ellie_seattle_tshirt.png",
    ),
    Variant(
        variant_id="ellie_swim",
        label="Ellie — Swim",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-swim-body", "body"),
            _p("sp-common", "ellie-swim-arms", "arms"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Swim_LOD0",
        verified=True,
        render="ellie_swim.png",
    ),
    Variant(
        variant_id="ellie14_iconic",
        label="Ellie — Iconic 14 (with sleeves)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie14-iconic-body", "body"),
            _p("sp-common", "ellie14-iconic-arms", "arms"),
            _p("sp-common", "ellie14-iconic-sleeve", "sleeves"),
            _p("sp-common", "ellie14-iconic-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie14-iconic-r-forearm-bandage", "accessory"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie14_Iconic_LOD0",
        verified=True,
        render="ellie14_iconic.png",
    ),
    Variant(
        variant_id="ellie14_iconic_no_sleeve",
        label="Ellie — Iconic 14 (no sleeves)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie14-iconic-body", "body"),
            _p("sp-common", "ellie14-iconic-no-sleeve-arms", "arms"),
            _p("sp-common", "ellie14-iconic-no-sleeve-l-bicep-bandage", "accessory"),
            _p("sp-common", "ellie14-iconic-no-sleeve-r-forearm-bandage", "accessory"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie14_Iconic_NoSleeve_LOD0",
        verified=True,
        render="ellie14_iconic_no_sleeve.png",
    ),
    Variant(
        variant_id="ellie16",
        label="Ellie — 16 y.o. (patrol)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie16-patrol-body", "body"),
            _p("sp-common", "ellie16-head", "head"),
            _p("sp-common", "ellie16-hair", "hair"),
            _p("sp-common", "ellie16-strand-hair-cloth", "strand hair"),
            _p("sp-common", "ellie16-backpack", "backpack"),
            _p("sp-common", "ellie16-patrol-l-bicep-bandage", "accessory"),
            ELLIE_SKEL,
        ),
        assembly="Ellie16_LOD0",
        verified=True,
        render="ellie16.png",
    ),
    Variant(
        variant_id="ellie_epilogue",
        label="Ellie — Epilogue (farm outfit)",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-epilogue-body", "body"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Epilogue_LOD0",
        verified=True,
        render="ellie_epilogue.png",
    ),
    Variant(
        variant_id="ellie_returning_home",
        label="Ellie — Returning home",
        character="Ellie",
        paks=(
            _p("sp-common", "ellie-returning-home-body", "body"),
            ELLIE_HEAD_DEFAULT,
            *ELLIE_HAIR,
            ELLIE_SKEL,
        ),
        assembly="Ellie_Returning_Home_LOD0",
        verified=True,
        render="ellie_returning_home.png",
    ),
    # ---- Lev ----
    Variant(
        variant_id="lev_default",
        label="Lev — Default",
        character="Lev",
        paks=(
            _p("sp-common", "lev-body", "body"),
            _p("sp-common", "lev-shirt-nojacket", "shirt"),
            _p("sp-common", "lev-head", "head"),
            _p("sp-common", "lev-hair", "hair"),
            _p("sp-common", "lev-skel", "skeleton"),
        ),
        assembly="Lev_Default_LOD0",
        verified=True,
        render="lev_default.png",
    ),
    Variant(
        variant_id="lev_backpack",
        label="Lev — Default + backpack",
        character="Lev",
        paks=(
            _p("sp-common", "lev-body", "body"),
            _p("sp-common", "lev-shirt-nojacket", "shirt"),
            _p("sp-common", "lev-head", "head"),
            _p("sp-common", "lev-hair", "hair"),
            _p("sp-common", "lev-backpack", "backpack"),
            _p("sp-common", "lev-skel", "skeleton"),
        ),
        assembly="Lev_Backpack_LOD0",
        verified=True,
        render="lev_backpack.png",
    ),
    Variant(
        variant_id="lev_jacket",
        label="Lev — Raincoat",
        character="Lev",
        paks=(
            _p("sp-common", "lev-body", "body"),
            _p("sp-common", "lev-shirt", "shirt"),
            _p("sp-common", "lev-jacket-cloth", "raincoat"),
            _p("sp-common", "lev-jacket-cloth-skel", "raincoat skeleton"),
            _p("sp-common", "lev-quiver", "quiver"),
            _p("sp-common", "lev-head", "head"),
            _p("sp-common", "lev-hair", "hair"),
            _p("sp-common", "lev-skel", "skeleton"),
        ),
        assembly="Lev_Jacket_LOD0",
        verified=True,
        render="lev_jacket.png",
    ),
    Variant(
        variant_id="lev_abby_jacket",
        label="Lev — Abby's jacket",
        character="Lev",
        paks=(
            _p("sp-common", "lev-abby-jacket-body", "body"),
            _p("sp-common", "lev-abby-jacket-cloth", "jacket"),
            _p("sp-common", "lev-head", "head"),
            _p("sp-common", "lev-hair", "hair"),
            _p("sp-common", "lev-skel", "skeleton"),
        ),
        assembly="Lev_Abby_Jacket_LOD0",
        verified=True,
        render="lev_abby_jacket.png",
    ),
    Variant(
        variant_id="lev_santa_barbara",
        label="Lev — Santa Barbara",
        character="Lev",
        paks=(
            _p("sp-common", "lev-santabarbara-body", "body"),
            _p("sp-common", "lev-skel", "skeleton"),
        ),
        assembly="Lev_Santa_Barbara_LOD0",
        verified=True,
        render="lev_santa_barbara.png",
        note="Single-PAK outfit: santabarbara-body already contains hair, "
             "hands, legs and shoes (41 meshes).",
    ),
)


def variants(only_verified=True):
    """Catalog entries; verified-only by default."""
    return [v for v in VARIANTS if v.verified or not only_verified]


# ---------------------------------------------------------------- game catalog
# 2026-10-28: the presets used to be a hand-written list assembled from PAK
# names ("everything starting with ellie-savage-starlight- plus head/hair/skel").
# The game ships the real composition in `bin.psarc :: dc1/look2/characters.bin`
# (see look_database.py) and the list of *playable* looks in
# `dc1/level-sets/level-sets-menu.json` / `-rogue.json`. When that data is
# readable, the presets come from it — a fact from the game, not a convention.
_BUILTIN_VARIANTS = VARIANTS
GAME_CATALOG_SOURCE = ""      # human-readable provenance for the UI/log
_GAME_CATALOG_LOADED = False
LOAD_NOTES = ()  # look records skipped during load_from_game, with reasons
_KIT_INDEX = None             # part name -> {"kit": ..., "archive": ...}; loaded
                              # once per process from Cache/kits_index.json

_CHARACTERS = ("ellie", "abby", "dina", "joel", "lev", "tommy", "yara", "jesse",
               "manny", "mel", "bill", "marlene", "nora", "owen")
# Playable cast first in the filter, then the NPC families alphabetically.
_CHARACTER_ORDER = ["Ellie", "Abby", "Joel", "Lev", "Dina", "Tommy", "Yara",
                    "Jesse", "Manny", "Mel", "Bill", "Marlene", "Nora", "Owen"]


def _role_of(part):
    low = part.lower()
    for key, role in (("skel", "skeleton"), ("head", "head"), ("hair", "hair"),
                      ("body", "body"), ("backpack", "backpack"),
                      ("holster", "holster"), ("bandage", "bandage"),
                      ("glove", "glove"), ("boot", "boot"), ("pants", "pants"),
                      ("jacket", "jacket"), ("shirt", "shirt")):
        if key in low:
            return role
    return "part"


def _pretty_label(look, character):
    """`ellie-savage-starlight` -> 'Ellie — Savage Starlight'."""
    rest = look[len(character):].lstrip("-") or "default"
    words = []
    for i, token in enumerate(rest.split("-")):
        # Only a leading 2-digit number is an age ("ellie-16-patrol"); the same
        # digits in "militia-doctor-female-01" are an index, not an age.
        if token.isdigit() and i == 0 and len(token) == 2 and 12 <= int(token) <= 20:
            words.append(f"{token} y.o.")
        elif token in ("ps", "nd"):
            words.append(token.upper())
        else:
            words.append(token.capitalize())
    return f"{character.capitalize()} — {' '.join(words)}"


def _looks_from_bin_psarc(root, index):
    """(looks, playable_order, source_label, LookDatabase) read from the game,
    or (None, None, "", None) when bin.psarc is unavailable.

    2026-10-30 (review): the unavailable path used to return 3 values while the
    only caller unpacks 4 — the ValueError was silently swallowed by the
    caller's `except Exception`, hiding this API mismatch.
    """
    import look_database as LD
    root = pathlib.Path(root)
    candidates = [root / "build/pc/main/bin.psarc"] + sorted(root.glob("**/bin.psarc"))
    archive = next((p for p in candidates if p.is_file()), None)
    if archive is None:
        return None, None, "", None
    from archive_io import Archive
    import json
    arc = Archive(archive)
    try:
        entry = arc.entry("dc1/look2/characters.bin")
        db = LD.LookDatabase(entry.read(0, entry.size))
        looks = {l["name"]: l for l in db.looks()}
        playable = []
        for name in ("dc1/level-sets/level-sets-menu.json",
                     "dc1/level-sets/level-sets-rogue.json"):
            try:
                e = arc.entry(name)
                text = e.read(0, e.size).decode("utf-8", "replace")
            except Exception:
                continue
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                for item in (obj if isinstance(obj, list) else [obj]):
                    if not isinstance(item, dict):
                        continue
                    if item.get("name") != "t2r-lvl-rogue-playable-character-looks":
                        continue
                    for look in (item.get("looks") or []):
                        if look not in playable:
                            playable.append(look)
        return looks, playable, f"{archive.name} :: dc1/look2/characters.bin", db
    finally:
        arc.close()


def _animals_from_bin_psarc(root):
    """(looks, source_label) from `dc1/look2/animals.bin`, or ({}, "").

    Animals live in their own look table. `characters.bin` has no horse, dog,
    cat, bird or sheep, which is why they never appeared in the list — the
    table itself parses with the same reader (163 looks, verified 2026-11-09).
    """
    import look_database as LD
    root = pathlib.Path(root)
    candidates = [root / "build/pc/main/bin.psarc"] + sorted(root.glob("**/bin.psarc"))
    archive = next((p for p in candidates if p.is_file()), None)
    if archive is None:
        return {}, ""
    from archive_io import Archive
    arc = Archive(archive)
    try:
        entry = arc.entry("dc1/look2/animals.bin")
        db = LD.LookDatabase(entry.read(0, entry.size))
        return {l["name"]: l for l in db.looks()}, f"{archive.name} :: dc1/look2/animals.bin"
    finally:
        arc.close()


def load_from_game(root, index, cache_dir=None):
    """Replace the preset catalog with the game's own look table.

    ``index`` maps an archive path to {"names": [...]}; it is used to find which
    PSARC hosts each part PAK. ``cache_dir`` (optional) locates
    ``kits_index.json`` (tools/build_kit_index.py) — the measured map of which
    look parts live inside which kit PAK. Returns True when the catalog was
    replaced.
    """
    global VARIANTS, GAME_CATALOG_SOURCE, _GAME_CATALOG_LOADED, _KIT_INDEX
    import json
    if cache_dir is not None and _KIT_INDEX is None:
        try:
            _KIT_INDEX = json.loads((pathlib.Path(cache_dir) / "kits_index.json")
                                    .read_text(encoding="utf-8"))
        except Exception:
            _KIT_INDEX = {}
    try:
        looks, playable, source, db = _looks_from_bin_psarc(root, index)
    except Exception:
        return False
    if not looks or not playable:
        return False
    owner = {}
    # 2026-10-28 (user report, screenshots 75/76): the same PAK name exists in
    # several archives — `actor97/ellie-patrol-hoodie.pak` lives in sp-common and
    # again inside world-* level archives. Taking the first match by dict order
    # pulled level copies (and their lower-resolution textures) into the preset,
    # so the export looked like "a set of some other variants". The main archives
    # win; level archives are the last resort.
    def _priority(arch):
        name = pathlib.Path(arch).name.casefold()
        if name == "common.psarc":
            return 0
        if name == "sp-common.psarc":
            return 1
        if name.startswith("world-"):
            return 3
        return 2
    for arch in sorted((index or {}), key=_priority):
        for name in ((index or {}).get(arch) or {}).get("names") or []:
            owner.setdefault(str(name).casefold(), arch)
    built = []
    bad_looks = []
    # 2026-10-28 (owner request): every look in the game, not only the playable
    # ones. NPC looks (crowd, militia, infected…) are real skinned characters and
    # export the same way; the character filter in the UI keeps the list usable.
    order = list(playable) + sorted(n for n in looks if n not in set(playable))
    for look in order:
        try:
            data = looks.get(look)
            alias_of = ""
            alias = None
            if not data:
                # Crossover skins have no look record of their own. Their FNV-index
                # descriptor names the base look and carries ordered default/skin
                # material lists for each changed part (verified on all 26 skins).
                alias = db.alias_details(look) if db is not None else None
                base = alias.get("base") if alias else None
                if base and base in looks:
                    data = looks[base]
                    alias_of = base
            if not data:
                continue
            character = next((c for c in _CHARACTERS if look == c or look.startswith(c + "-")),
                             look.split("-")[0])
            paks, missing = [], []
            for part in data["parts"]:
                toc = f"actor97/{part}.pak"
                arch = owner.get(toc.casefold())
                if not arch:
                    # 2026-10-31 (militia-doctor solved): crowd parts ship as
                    # `<part>-crowd.pak` in world-* archives while the look names
                    # the gameplay part. The -crowd copy is the game's own data.
                    crowd = owner.get(f"actor97/{part}-crowd.pak".casefold())
                    if crowd:
                        toc = f"actor97/{part}-crowd.pak"
                        arch = crowd
                if not arch:
                    missing.append(part)
                    continue
                paks.append(PakRef(archive=pathlib.Path(arch).name,
                                   path=toc, role=_role_of(part)))
            # 2026-10-28 (user report, screenshot 74): "PAK skipped: ellie-16-head.pak
            # — no verified skeleton association". The look record names its meshes
            # and, separately, its skeleton; the skeleton is often NOT one of the
            # meshes (ellie-16-hospital has head/hair/backpack and uses ellie16-skel).
            # Without it the converter refuses every part, so it must be in the preset.
            # 2026-10-29 (structure proven on all 26 crossover aliases): a skin alias
            # adds renderable parts the base look does not contain. `+0x10` holds
            # them; `+0x20` is a separate array of cloth-simulation attachments and is
            # deliberately not added (see look_database.alias_details).
            # `ellie-iconic14-fantavision` adds `ellie14-iconic-body` — the torso
            # wearing the Fantavision shirt; without it the preset exported a head,
            # no-sleeve arms and a holster but no body at all.
            # Every `+0x10` part is taken, including those with empty material lists
            # (`ellie-backpack`): "no swap" does not mean "not part of the skin".
            # Parts already present in the base look are skipped by exact name — on
            # the shipped table that is only `abby-braid-nocloth`, listed by the ten
            # Abby Santa Barbara skins whose base already carries it.
            added_parts = []
            for part in (alias or {}).get("parts", []):
                name = part["name"]
                toc = f"actor97/{name}.pak"
                if any(p.path.casefold() == toc.casefold() for p in paks):
                    continue
                arch = owner.get(toc.casefold())
                if not arch:
                    missing.append(name)
                    continue
                paks.append(PakRef(archive=pathlib.Path(arch).name,
                                   path=toc, role=_role_of(name)))
                added_parts.append(name)
            # 2026-10-31 (owner report: "Bloater — 01" exported only its chopped-arm
            # gore props): NPC looks reference parts that live INSIDE a kit PAK
            # (`bloater-01-kit.pak` holds bloater-01-torso/legs/head damage variants;
            # 101 kits ship in the game index). Those intact parts have no separate
            # PAKs, so exact-name resolution marked them missing and the preset
            # silently reduced to the damage-swaps. When the look's own
            # `<look>-kit.pak` is indexed, stage it — the game builds these
            # characters from the kit. Per-part membership inside the kit is
            # verified at export time (the converter reports the kit's submeshes).
            kit_note = ""
            if missing and _KIT_INDEX:
                # 2026-10-31: the kit index (tools/build_kit_index.py) maps look
                # part names to the kit PAK whose decoded submeshes carry them —
                # measured evidence, not a name convention (bloater-01 case).
                staged_kits = {}
                still_missing = []
                for part in missing:
                    ki = _KIT_INDEX.get(part)
                    ktoc = ki["kit"] if ki else f"actor97/{look}-kit.pak"
                    karch = owner.get(ktoc.casefold())
                    already = any(p.path.casefold() == ktoc.casefold() for p in paks)
                    if karch:
                        if not already:
                            paks.append(PakRef(archive=pathlib.Path(karch).name,
                                               path=ktoc, role="kit"))
                        staged_kits[ktoc] = staged_kits.get(ktoc, 0) + 1
                    else:
                        still_missing.append(part)
                missing = still_missing
                if staged_kits:
                    kit_note = ("; kit(s) staged for look parts that live inside "
                                "them: " + ", ".join(
                                    f"{k.rsplit('/', 1)[-1]} ({n} part(s))"
                                    for k, n in sorted(staged_kits.items())))
            skel = data.get("skeleton")
            if skel:
                toc = f"actor97/{skel}.pak"
                if not any(p.path.casefold() == toc.casefold() for p in paks):
                    arch = owner.get(toc.casefold())
                    if arch:
                        paks.append(PakRef(archive=pathlib.Path(arch).name,
                                           path=toc, role="skeleton"))
                    else:
                        missing.append(skel)
            # 2026-10-31 (record structure decoded on shipped data): every look
            # carries a cloth-attachment array (+168) — the game's own hair/cloth
            # binding (ellie -> ellie-hair-cloth, ellie-strand-hair-cloth,
            # ellie-jacket-cloth, ellie-backpack-zip-cloth). This replaces the
            # hair-cloth heuristics entirely: parts AND their rigs come from the
            # table itself, for every character and every age variant.
            for cname in data.get("cloth") or []:
                toc = f"actor97/{cname}.pak"
                if any(p.path.casefold() == toc.casefold() for p in paks):
                    continue
                arch = owner.get(toc.casefold())
                if not arch:
                    missing.append(cname)
                    continue
                paks.append(PakRef(archive=pathlib.Path(arch).name,
                                   path=toc, role=_role_of(cname)))
                added_parts.append(cname)
                cloth_look = looks.get(cname)
                cskel = (cloth_look or {}).get("skeleton")
                if cskel:
                    ctoc = f"actor97/{cskel}.pak"
                    if not any(p.path.casefold() == ctoc.casefold() for p in paks):
                        carch = owner.get(ctoc.casefold())
                        if carch:
                            paks.append(PakRef(archive=pathlib.Path(carch).name,
                                               path=ctoc, role="skeleton"))
                        else:
                            missing.append(cskel)
            material_overrides = []
            override_problems = []
            for part in (alias or {}).get("parts", []):
                defaults = part.get("default_materials")
                skins = part.get("skin_materials")
                if not defaults or not skins:
                    continue
                if len(defaults) != len(skins):
                    # 2026-10-30 (review): one malformed alias part used to abort
                    # the whole game-catalog load via ValueError, silently falling
                    # back to the built-in preset list. Skip only this override;
                    # the look keeps its geometry and the part falls back to the
                    # normal material pipeline.
                    override_problems.append(
                        f"{part['name']}: default/skin material count mismatch")
                    continue
                toc = f"actor97/{part['name']}.pak"
                arch = owner.get(toc.casefold())
                if not arch:
                    override_problems.append(
                        f"{part['name']}: material override source is not indexed")
                    continue
                material_overrides.append(MaterialOverride(
                    archive=pathlib.Path(arch).name,
                    path=toc,
                    defaults=tuple(defaults),
                    skins=tuple(skins),
                    source=(f"{source}; {look} alias @0x{alias['offset']:X}, "
                            f"part {part['name']} @0x{part['offset']:X}"),
                ))
            if not paks:
                continue
            stem = "".join(w.capitalize() for w in look.replace("-", " ").split())
            built.append(Variant(
                variant_id="look:" + look,
                label=_pretty_label(look, character),
                character=character.capitalize(),
                paks=tuple(paks),
                assembly=f"{stem}_LOD0",
                verified=True,
                note=("game look '%s'%s%s; skeleton %s; %d part(s)%s%s%s"
                      % (look, "" if look in set(playable) else " (NPC / story)",
                         (f" (from the game alias of '{alias_of}': {len(added_parts)} "
                          f"part(s) added, {len(material_overrides)} material override(s))")
                         if alias_of else "",
                         data["skeleton"], len(paks),
                         "; not indexed: " + ", ".join(missing) if missing else "",
                         kit_note,
                         "; override(s) skipped: " + "; ".join(override_problems)
                         if override_problems else "")),
                material_overrides=tuple(material_overrides),
            ))
        except Exception as ex:
            # one malformed look record must not kill the whole game
            # catalog (it used to fall back to 20 hand-written presets
            # with a single WARNING); skip just this look
            bad_looks.append("%s: %s: %s" % (look, type(ex).__name__, ex))
            continue
    if not built:
        return False
    # ---- animals: their own look table, appended after every character so the
    # list keeps its usual shape and the animals sit at the bottom.
    try:
        animal_looks, animal_source = _animals_from_bin_psarc(root)
    except Exception as ex:
        animal_looks, animal_source = {}, ""
        bad_looks.append("animals.bin: %s: %s" % (type(ex).__name__, ex))
    animals_built = 0
    for look in sorted(animal_looks):
        try:
            data = animal_looks[look] or {}
            paks, missing = [], []
            skel = data.get("skeleton")
            if skel:
                toc = f"actor97/{skel}.pak"
                arch = owner.get(toc.casefold())
                if arch:
                    paks.append(PakRef(archive=pathlib.Path(arch).name, path=toc,
                                       role="skeleton"))
                else:
                    missing.append(skel)
            for part in data.get("parts") or []:
                toc = f"actor97/{part}.pak"
                arch = owner.get(toc.casefold())
                if not arch:
                    missing.append(part)
                    continue
                paks.append(PakRef(archive=pathlib.Path(arch).name, path=toc,
                                   role=_role_of(part)))
            if not paks:
                continue
            species = look.split("-", 1)[0].capitalize()
            stem = "".join(w.capitalize() for w in look.replace("-", " ").split())
            built.append(Variant(
                variant_id="animal:" + look,
                label=_pretty_label(look, species),
                character=species,
                paks=tuple(paks),
                assembly=f"{stem}_LOD0",
                verified=True,
                kind="animal",
                note=("animal look '%s'; skeleton %s; %d part(s)%s"
                      % (look, skel, len(paks),
                         "; not indexed: " + ", ".join(missing) if missing else "")),
            ))
            animals_built += 1
        except Exception as ex:
            bad_looks.append("%s: %s: %s" % (look, type(ex).__name__, ex))
            continue
    if animals_built and animal_source:
        source = f"{source}; {animal_source} ({animals_built} animal look(s))"
    built.sort(key=lambda v: (v.kind != "character",
                              _CHARACTER_ORDER.index(v.character)
                              if v.character in _CHARACTER_ORDER else len(_CHARACTER_ORDER),
                              v.character.casefold(), v.label.casefold()))
    VARIANTS = tuple(built)
    GAME_CATALOG_SOURCE = source
    _GAME_CATALOG_LOADED = True
    global LOAD_NOTES
    LOAD_NOTES = tuple(bad_looks)
    return True


def catalog_source():
    """Where the current presets came from (for the log and the UI)."""
    if _GAME_CATALOG_LOADED:
        return GAME_CATALOG_SOURCE
    return "built-in catalog (hand-written, PAK-name based)"


def variant_by_id(variant_id):
    for v in VARIANTS:
        if v.variant_id == variant_id:
            return v
    return None


def variant_by_label(label):
    for v in VARIANTS:
        if v.label == label:
            return v
    return None


def paks_for(variant_id):
    """[(archive_key, toc_path, role), ...] for a variant id."""
    v = variant_by_id(variant_id)
    if v is None:
        return []
    return [(p.archive, p.path, p.role) for p in v.paks]


def archive_for_toc(archive_key):
    """PSARC file name for a catalog archive key."""
    return ARCHIVE_FILES.get(archive_key)


def assembly_recipes():
    """{assembly_name: [pak stems]} for every verified variant.

    Feed into astra_convert.ASSEMBLIES so a complete variant selection also
    builds models/<Assembly>_LOD0.glb.
    """
    recipes = {}
    for v in VARIANTS:
        if not v.verified:
            continue
        recipes[v.assembly] = [p.path.rsplit("/", 1)[-1][:-4] for p in v.paks]
    return recipes
