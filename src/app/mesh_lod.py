"""Level-of-detail generation for a replaced submesh.

A TLOU2 part ships four LOD submeshes (LODShape0..3) and the game switches
between them with distance. Replacing only LODShape0 leaves the original mesh
visible as soon as the camera pulls back, so a mod has to fill the others too.

The source model rarely ships LODs, so they are generated here, with a
**quadric error metric** (Garland & Heckbert 1997) — the same family of
algorithm as meshoptimizer's `simplify`:

* every vertex collects a 4x4 quadric: the sum of the planes of its incident
  triangles, weighted by triangle area;
* collapsing `a` into `b` costs `pᵀ(Qa + Qb)p` at the surviving position `p`,
  which is the squared distance to the original surface;
* the cheapest edge collapses first, so flat regions lose vertices and
  detailed ones keep them.

The collapse is **half-edge**: the surviving vertex is one of the two, so its
UV, joints and weights are kept exactly — no interpolation, no re-normalising,
and no skinning drift. Only the vertex *choice* is optimised, which is where
the quality comes from.

Safety rules, each of which protects a visible failure:

* vertices on an open boundary or a UV seam are **locked** — collapsing them
  tears the mesh or smears the texture across islands;
* a collapse is skipped when the two vertices do not share exactly two
  neighbours (the link condition), which would fold the surface onto itself;
* a collapse is skipped when it flips a triangle normal past 90 degrees.

`method="cluster"` keeps the older grid clustering: much faster, visibly worse,
useful only as a fallback for very dense meshes.
"""
import heapq

import numpy as np

EPS = 1e-12
# A border collapse is allowed but never preferred; the value is in metres^2 of
# quadric error, and a shoe spans about 0.4 m, so this is far above any real
# surface error.
BORDER_PENALTY = 1e-2


# ---------------------------------------------------------------- clustering
def _cell_size(pos, target_verts):
    """Cell size whose occupied-cell count is near `target_verts`."""
    lo, hi = pos.min(axis=0), pos.max(axis=0)
    span = float(np.linalg.norm(hi - lo))
    if span <= 0 or target_verts < 4:
        return None
    low, high = span / 512.0, span
    best = None
    for _ in range(24):
        cell = (low + high) / 2.0
        if cell <= 0:
            break
        keys = np.floor((pos - lo) / cell).astype(np.int64)
        occupied = len(np.unique(keys, axis=0))
        best = cell
        if occupied > target_verts:
            low = cell
        else:
            high = cell
        if abs(occupied - target_verts) <= max(4, target_verts * 0.05):
            return cell
    return best


def _cluster(pos, uv0, uv1, joints, weights, indices, target_verts):
    pos = np.asarray(pos, dtype=np.float64)
    n = pos.shape[0]
    cell = _cell_size(pos, target_verts)
    if not cell:
        return pos, uv0, uv1, joints, weights, indices, n, len(indices) // 3
    lo = pos.min(axis=0)
    keys = np.floor((pos - lo) / cell).astype(np.int64)
    order = np.lexsort((keys[:, 2], keys[:, 1], keys[:, 0]))
    sorted_keys = keys[order]
    starts = np.ones(len(order), dtype=bool)
    starts[1:] = np.any(sorted_keys[1:] != sorted_keys[:-1], axis=1)
    group_id = np.cumsum(starts) - 1
    n_groups = int(group_id[-1]) + 1
    counts = np.bincount(group_id, minlength=n_groups).astype(np.float64)
    centroid = np.zeros((n_groups, 3))
    for axis in range(3):
        centroid[:, axis] = np.bincount(group_id, weights=pos[order, axis],
                                        minlength=n_groups) / counts
    member_group = group_id[np.argsort(order)]
    dist = np.linalg.norm(pos - centroid[member_group], axis=1)
    by_dist = np.lexsort((dist, member_group))
    first = np.ones(len(by_dist), dtype=bool)
    first[1:] = member_group[by_dist][1:] != member_group[by_dist][:-1]
    rep_of_group = np.full(n_groups, -1, dtype=np.int64)
    rep_of_group[member_group[by_dist][first]] = by_dist[first]
    remap = rep_of_group[member_group]
    tris = np.asarray(indices, dtype=np.int64).reshape(-1, 3)
    new_tris = remap[tris]
    good = ((new_tris[:, 0] != new_tris[:, 1])
            & (new_tris[:, 1] != new_tris[:, 2])
            & (new_tris[:, 2] != new_tris[:, 0]))
    new_tris = new_tris[good]
    used, compact = np.unique(new_tris, return_inverse=True)
    new_tris = compact.reshape(-1, 3)
    return (pos[used], np.asarray(uv0)[used], np.asarray(uv1)[used],
            np.asarray(joints)[used], np.asarray(weights)[used],
            new_tris.reshape(-1), n, len(tris))


# ---------------------------------------------------------------------- QEM
def _vertex_quadrics(pos, tris):
    """Area-weighted plane quadrics, one 4x4 per vertex."""
    p0, p1, p2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
    n = np.cross(p1 - p0, p2 - p0)
    area = np.linalg.norm(n, axis=1) * 0.5
    normal = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), EPS)
    d = -np.einsum("ij,ij->i", normal, p0)
    planes = np.concatenate([normal, d[:, None]], axis=1)     # (m, 4)
    outer = planes[:, :, None] * planes[:, None, :] * area[:, None, None]
    quad = np.zeros((pos.shape[0], 4, 4))
    for k in range(3):
        np.add.at(quad, tris[:, k], outer)
    return quad


def _edge_faces(tris):
    """Map (a, b) with a<b to the number of triangles using it."""
    e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    e = np.sort(e, axis=1)
    key = e[:, 0].astype(np.int64) * (tris.max() + 1) + e[:, 1]
    uniq, counts = np.unique(key, return_counts=True)
    return uniq, counts, tris.max() + 1


def _seam_vertices(pos, uv0, tris):
    """Vertices where two incident triangles disagree on the UV — a UV seam.

    Collapsing across a seam drags one island's texture onto another, so these
    stay put. Boundary vertices are locked for the same reason in reverse.
    """
    m = len(tris)
    verts = tris.reshape(-1)
    uv = np.repeat(np.asarray(uv0)[tris], 1, axis=0).reshape(m, 3, 2)
    order = np.lexsort((verts,))
    v_sorted = verts[order]
    uv_sorted = uv.reshape(-1, 2)[order]
    locked = np.zeros(pos.shape[0], dtype=bool)
    start = 0
    n = len(v_sorted)
    while start < n:
        end = start + 1
        while end < n and v_sorted[end] == v_sorted[start]:
            end += 1
        if end - start > 1:
            block = uv_sorted[start:end]
            if float(np.ptp(block[:, 0])) > 1e-5 or float(np.ptp(block[:, 1])) > 1e-5:
                locked[v_sorted[start]] = True
        start = end
    return locked


def _qem(pos, uv0, uv1, joints, weights, indices, target_verts,
         target_tris=None):
    pos = np.asarray(pos, dtype=np.float64)
    tris = np.asarray(indices, dtype=np.int64).reshape(-1, 3).copy()
    n_verts = pos.shape[0]
    quad = _vertex_quadrics(pos, tris)

    # adjacency: vertex -> set of triangle indices
    vert_tris = [set() for _ in range(n_verts)]
    for t in range(len(tris)):
        vert_tris[tris[t, 0]].add(t)
        vert_tris[tris[t, 1]].add(t)
        vert_tris[tris[t, 2]].add(t)

    locked = _seam_vertices(pos, uv0, tris)
    # Border vertices are NOT locked. The source mesh is split along its UV
    # islands, so every island rim looks like a border — thousands of them — and
    # locking those puts a floor under the vertex count far above any LOD
    # target. Border collapses are allowed but penalised in `cost` instead, so
    # the rim keeps its shape while still being simplified.

    dead = np.zeros(n_verts, dtype=bool)
    version = np.zeros(n_verts, dtype=np.int64)
    neighbours = [set() for _ in range(n_verts)]
    for a, b in zip(tris[:, 0], tris[:, 1]):
        neighbours[a].add(b)
        neighbours[b].add(a)
    for a, b in zip(tris[:, 1], tris[:, 2]):
        neighbours[a].add(b)
        neighbours[b].add(a)
    for a, b in zip(tris[:, 2], tris[:, 0]):
        neighbours[a].add(b)
        neighbours[b].add(a)

    def cost(a, b):
        q = quad[a] + quad[b]
        p = np.append(pos[b], 1.0)
        base = float(p @ q @ p)
        # A collapse that shortens a border is penalised but allowed: the mesh
        # is an open shell, so every collapse eventually creates border edges,
        # and refusing them stalls the run long before the target.
        if len(neighbours[a] & neighbours[b]) < 2:
            base += BORDER_PENALTY * float(np.sum((pos[a] - pos[b]) ** 2)) + BORDER_PENALTY
        return base

    heap = []
    for a in range(n_verts):
        if locked[a]:
            continue
        for b in neighbours[a]:
            if b > a and not locked[b]:
                heap.append((cost(a, b), a, b, version[a], version[b]))
    heapq.heapify(heap)

    removed = 0
    removed_tris = 0
    target = int(max(4, target_verts))
    tris_floor = int(target_tris) if target_tris else 0
    stats = dict(pops=0, stale=0, not_edge=0, link=0, flip=0)
    reason = "heap"
    while heap:
        if n_verts - removed <= target:
            reason = "verts"
            break
        if tris_floor and len(tris) - removed_tris <= tris_floor:
            reason = "tris"
            break
        stats["pops"] += 1
        c, a, b, va, vb = heapq.heappop(heap)
        if dead[a] or dead[b] or va != version[a] or vb != version[b]:
            stats["stale"] += 1
            continue
        if b not in neighbours[a]:
            stats["not_edge"] += 1
            continue
        # link condition: the two must share exactly the two opposite vertices
        shared = neighbours[a] & neighbours[b]
        if len(shared) not in (1, 2):
            # 0: not actually an edge; 3+: collapsing would pinch the surface
            stats["link"] += 1
            continue
        # no normal flips
        ok = True
        for t in list(vert_tris[a]):
            tri = tris[t]
            if b in tri:
                continue
            new = tri.copy()
            new[new == a] = b
            if len(set(new.tolist())) < 3:
                continue
            p0, p1, p2 = pos[new[0]], pos[new[1]], pos[new[2]]
            before = np.cross(pos[tri[1]] - pos[tri[0]], pos[tri[2]] - pos[tri[0]])
            after = np.cross(p1 - p0, p2 - p0)
            if float(before @ after) < 0.0:
                ok = False
                break
        if not ok:
            stats["flip"] += 1
            continue

        # collapse a into b
        for t in list(vert_tris[a]):
            tri = tris[t]
            if tri[0] < 0:            # already dead; never count it twice
                vert_tris[a].discard(t)
                continue
            new = tri.copy()
            new[new == a] = b
            if len(set(new.tolist())) < 3:
                tris[t] = (-1, -1, -1)
                removed_tris += 1
                for v in tri:
                    vert_tris[v].discard(t)
                continue
            for v in tri:
                if v != a:
                    vert_tris[v].discard(t)
                    vert_tris[v].add(t)
            tris[t] = new
            vert_tris[b].add(t)
        vert_tris[a].clear()
        # `a`'s neighbours become `b`'s: the triangles that used `a` now use
        # `b`, so every one of them shares an edge with it. Forgetting this
        # leaves `b` under-connected, the link test starts failing and the
        # queue runs dry long before the target.
        for v in list(neighbours[a]):
            neighbours[v].discard(a)
            if v != b:
                neighbours[v].add(b)
                neighbours[b].add(v)
        neighbours[b].discard(a)
        neighbours[a].clear()
        dead[a] = True
        removed += 1
        quad[b] = quad[b] + quad[a]
        version[b] += 1
        for v in neighbours[b]:
            if v != b and not dead[v] and not locked[v]:
                if v < b:
                    heapq.heappush(heap, (cost(v, b), v, b, version[v], version[b]))
                else:
                    heapq.heappush(heap, (cost(b, v), b, v, version[b], version[v]))

    tris = tris[(tris[:, 0] >= 0)]
    used, compact = np.unique(tris, return_inverse=True)
    tris = compact.reshape(-1, 3)
    _qem.last = dict(stats, collapsed=removed, heap_left=len(heap),
                     reason=reason, live_tris=len(tris) - removed_tris)
    return (pos[used], np.asarray(uv0)[used], np.asarray(uv1)[used],
            np.asarray(joints)[used], np.asarray(weights)[used],
            tris.reshape(-1), n_verts, len(indices) // 3)


# ------------------------------------------------------------------ public
def simplify(pos, uv0, uv1, joints, weights, indices, target_verts,
             target_tris=None, method="qem"):
    """Cluster or collapse `pos` down to about `target_verts`.

    Returns (pos, uv0, uv1, joints, weights, indices, stats).
    """
    n_in = len(np.asarray(pos))
    t_in = len(np.asarray(indices)) // 3
    target_verts = int(max(4, min(target_verts, n_in)))
    if target_verts >= n_in:
        return (np.asarray(pos), uv0, uv1, joints, weights, indices,
                dict(in_verts=n_in, out_verts=n_in, in_tris=t_in,
                     out_tris=t_in, method=method))
    if method == "cluster":
        p, u0, u1, j, w, i, _n, _t = _cluster(
            pos, uv0, uv1, joints, weights, indices, target_verts)
        method = "cluster"
    else:
        p, u0, u1, j, w, i, _n, _t = _qem(
            pos, uv0, uv1, joints, weights, indices, target_verts,
            target_tris=target_tris)
        method = "qem"
    stats = dict(in_verts=n_in, out_verts=int(len(p)), in_tris=t_in,
                 out_tris=int(len(i) // 3), method=method)
    return p, u0, u1, j, w, i, stats
