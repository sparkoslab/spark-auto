"""A small shape kit: numpy in, .glb out. Used by build_demo_pickup.py. Units are meters; +X driver's side, +Y up, +Z front."""
import json
import math
import struct

import numpy as np

A = lambda *p: np.array(p, float)
unit = lambda v: v / max(1e-12, np.linalg.norm(v))


def orient(V, F):
    """Faces all point outward. Neighbors are made to agree first, then a shape with a negative volume is turned inside out."""
    V, F = np.asarray(V, float), np.array(F, int)
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    F = F[np.linalg.norm(np.cross(b - a, c - a), axis=1) > 1e-12]
    _, same = np.unique(np.round(V, 6), axis=0, return_inverse=True)
    G, edges = same.reshape(-1)[F].tolist(), {}
    for i, t in enumerate(G):
        for k in range(3):
            x, y = t[k], t[(k + 1) % 3]
            edges.setdefault((min(x, y), max(x, y)), []).append((i, x < y))
    near = [[] for _ in G]
    for l in edges.values():
        if len(l) == 2:
            (i, p), (j, q) = l
            near[i].append((j, p == q))                    # the same direction on both sides means one of them is backward
            near[j].append((i, p == q))
    turn, mid = [None] * len(G), V.mean(0)
    vol = np.einsum("ij,ij->i", V[F[:, 0]] - mid, np.cross(V[F[:, 1]] - mid, V[F[:, 2]] - mid))
    for s in range(len(G)):
        if turn[s] is not None:
            continue
        turn[s], island = False, [s]
        for i in island:
            for j, odd in near[i]:
                if turn[j] is None:
                    turn[j] = turn[i] != odd
                    island.append(j)
        if sum(-vol[i] if turn[i] else vol[i] for i in island) < 0:
            for i in island:
                turn[i] = not turn[i]
    t = np.array(turn, bool)
    F[t] = F[t][:, ::-1]
    return V, F


def quads(a, b, wrap_a=False, wrap_b=False):
    F = []
    for i in range(a if wrap_a else a - 1):
        for j in range(b if wrap_b else b - 1):
            p, q, r, s = i * b + j, ((i + 1) % a) * b + j, ((i + 1) % a) * b + (j + 1) % b, i * b + (j + 1) % b
            F += [(p, q, r), (p, r, s)]
    return F


def spline(P, n=6, closed=False):
    P = np.asarray(P, float)
    if len(P) < 3 or n < 2:
        return P
    m, out = len(P), []
    for i in range(m if closed else m - 1):
        g = (lambda k: P[k % m]) if closed else (lambda k: P[min(max(k, 0), m - 1)])
        p0, p1, p2, p3 = g(i - 1), g(i), g(i + 1), g(i + 2)
        for t in np.arange(n) / n:
            out.append(.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3))
    return np.array(out if closed else out + [P[-1]])


def rbox(c, s, r=.012, k=2, rot=None):
    """A box with rounded edges."""
    h = np.asarray(s, float) / 2
    r = min(r, *(h * .98))
    ang = [q * math.pi / 2 + i * math.pi / 2 / k for q in range(4) for i in range(k + 1)]
    quad = [q for q in range(4) for _ in range(k + 1)]
    lat = [(-1, -math.pi / 2 + i * math.pi / 2 / k) for i in range(k + 1)] + [(1, i * math.pi / 2 / k) for i in range(k + 1)]
    sx, sz = [1, -1, -1, 1], [1, 1, -1, -1]
    V = [(sx[q] * (h[0] - r) + r * math.cos(t) * math.cos(a), sy * (h[1] - r) + r * math.sin(t), sz[q] * (h[2] - r) + r * math.cos(t) * math.sin(a)) for sy, t in lat for a, q in zip(ang, quad)]
    n = len(ang)
    F = quads(len(lat), n, wrap_b=True)
    for base in (0, (len(lat) - 1) * n):
        F += [(base, base + i, base + i + 1) for i in range(1, n - 1)]
    V = np.array(V)
    if rot is not None:
        V = V @ np.asarray(rot).T
    V = V + np.asarray(c, float)
    return consistent(V, F)


def consistent(V, F):
    """For convex shapes: turn each face outward on its own."""
    V, F = np.asarray(V, float), np.asarray(F, int)
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    n = np.cross(b - a, c - a)
    keep = np.linalg.norm(n, axis=1) > 1e-12
    F, n, mid = F[keep], n[keep], ((a + b + c) / 3)[keep] - V.mean(0)
    flip = np.einsum("ij,ij->i", n, mid) < 0
    F[flip] = F[flip][:, ::-1]
    return V, F


def rot(axis, deg):
    a, t = {"x": 0, "y": 1, "z": 2}[axis], math.radians(deg)
    m = np.eye(3)
    i, j = (a + 1) % 3, (a + 2) % 3
    m[i, i] = m[j, j] = math.cos(t)
    m[i, j], m[j, i] = -math.sin(t), math.sin(t)
    return m


def basis(d):
    d = unit(np.asarray(d, float))
    u = unit(np.cross(A(0, 1, 0) if abs(d[1]) < .9 else A(1, 0, 0), d))
    return u, np.cross(d, u), d


def lathe(prof, c=(0, 0, 0), d=(1, 0, 0), seg=24, closed=False):
    """prof: (radius, distance along d). Spun around the line through c."""
    u, v, w = basis(d)
    ring = [(math.cos(2 * math.pi * i / seg), math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    V = [np.asarray(c, float) + w * h + (u * x + v * y) * max(r, 1e-5) for r, h in prof for x, y in ring]
    return orient(V, quads(len(prof), seg, closed, True) + ([] if closed else [(0, i, i + 1) for i in range(1, seg - 1)] + [((len(prof) - 1) * seg, (len(prof) - 1) * seg + i + 1, (len(prof) - 1) * seg + i) for i in range(1, seg - 1)]))


def cyl(a, b, r, seg=16, r2=None, bev=.12):
    a, b = np.asarray(a, float), np.asarray(b, float)
    L = np.linalg.norm(b - a)
    r2 = r if r2 is None else r2
    e = min(r * bev, L * .3)
    return lathe([(0, 0), (r - e, 0), (r, e), (r2, L - e), (r2 - e, L), (0, L)], a, b - a, seg)


def sweep(prof, path, up=(0, 1, 0), closed=False):
    """prof: (sideways, up) points of the outline. Carried along the path."""
    P, V, up = np.asarray(path, float), [], np.asarray(up, float)
    n = len(P)
    for i in range(n):
        a = P[(i - 1) % n] if closed or i else P[0]
        b = P[(i + 1) % n] if closed or i < n - 1 else P[-1]
        t = unit(b - a)
        s = np.cross(up, t)
        s = unit(s) if np.linalg.norm(s) > 1e-6 else A(1, 0, 0)
        w = np.cross(t, s)
        k = 1.
        if closed or 0 < i < n - 1:
            k = 1 / max(.5, math.sqrt(max(.05, (1 + unit(P[i] - a) @ unit(b - P[i])) / 2)))
        V += [P[i] + s * x * k + w * y for x, y in prof]
    m = len(prof)
    F = quads(n, m, closed, True)
    if not closed:
        for base, tri in ((0, ears(prof)), ((n - 1) * m, ears(prof))):
            F += [(base + x, base + y, base + z) if base else (z, y, x) for x, y, z in tri]
    return orient(V, F)


def tube(path, r, seg=10, n=6, closed=False):
    P = spline(path, n, closed)
    V, m, prev = [], len(P), None
    for i in range(m):
        a, b = (P[(i - 1) % m], P[(i + 1) % m]) if closed else (P[max(0, i - 1)], P[min(m - 1, i + 1)])
        t = unit(b - a)
        if prev is None:
            prev = basis(t)[0]
        u = unit(prev - t * (prev @ t))
        prev, w = u, np.cross(t, u)
        q = r(i / (m - 1)) if callable(r) else r
        V += [P[i] + (u * math.cos(x) + w * math.sin(x)) * q for x in np.arange(seg) * 2 * math.pi / seg]
    F = quads(m, seg, closed, True)
    if not closed:
        F += [(0, i + 1, i) for i in range(1, seg - 1)] + [((m - 1) * seg, (m - 1) * seg + i, (m - 1) * seg + i + 1) for i in range(1, seg - 1)]
    return orient(V, F)


def helix(a, b, r, wire, turns, seg=8, per=14):
    a, b = np.asarray(a, float), np.asarray(b, float)
    u, v, _ = basis(b - a)
    n = int(turns * per)
    return tube([a + (b - a) * (.02 + .96 * i / n) + (u * math.cos(2 * math.pi * i / per) + v * math.sin(2 * math.pi * i / per)) * r for i in range(n + 1)], wire, seg, 1)


def ears(poly):
    """Splits a flat outline into triangles."""
    P = [tuple(map(float, p[:2])) for p in poly]
    idx = list(range(len(P)))
    area = sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1] for i in range(len(P)))
    if area < 0:
        idx.reverse()
    cr = lambda a, b, c: (P[b][0] - P[a][0]) * (P[c][1] - P[a][1]) - (P[b][1] - P[a][1]) * (P[c][0] - P[a][0])
    out, guard = [], 0
    while len(idx) > 3 and guard < 5000:
        guard += 1
        best = None
        for k in range(len(idx)):
            a, b, c = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            if cr(a, b, c) <= 1e-12:
                continue
            if any(cr(a, b, q) >= -1e-12 and cr(b, c, q) >= -1e-12 and cr(c, a, q) >= -1e-12 for q in idx if q not in (a, b, c)):
                continue
            best = k
            break
        if best is None:
            best = 0
        out.append((idx[best - 1], idx[best], idx[(best + 1) % len(idx)]))
        idx.pop(best)
    return out + [tuple(idx)]


def extrude(poly, h, place, bev=0.):
    """A flat outline pushed out to thickness h. place(a, b, c) puts it in the truck."""
    P = np.asarray(poly, float)
    if sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1] for i in range(len(P))) < 0:
        P = P[::-1]
    n = len(P)
    off = []
    for i in range(n):
        a, b = unit(P[i] - P[i - 1]), unit(P[(i + 1) % n] - P[i])
        q = A(a[1] + b[1], -a[0] - b[0])
        off.append(unit(q) / max(.4, math.sqrt(max(.05, (1 + a @ b) / 2))))
    off = np.array(off)
    rings = [(P - off * bev, 0), (P, bev), (P, h - bev), (P - off * bev, h)] if bev else [(P, 0), (P, h)]
    V = [place(x, y, z) for R, z in rings for x, y in R]
    T = ears(P)
    top = (len(rings) - 1) * n
    return orient(V, quads(len(rings), n, False, True) + [(c, b, a) for a, b, c in T] + [(top + a, top + b, top + c) for a, b, c in T])


def slab(P, t, side=1):
    """A curved panel (grid of points) given a thickness."""
    P = np.asarray(P, float)
    a, b = P.shape[:2]
    n = np.cross(np.gradient(P, axis=0), np.gradient(P, axis=1))
    n /= np.maximum(1e-12, np.linalg.norm(n, axis=2))[..., None]
    V = np.concatenate([P.reshape(-1, 3), (P - n * t * side).reshape(-1, 3)])
    top, m = quads(a, b), a * b
    edge = [i * b for i in range(a)] + [(a - 1) * b + j for j in range(1, b)] + [i * b + b - 1 for i in range(a - 2, -1, -1)] + list(range(b - 2, 0, -1))
    F = top + [(z + m, y + m, x + m) for x, y, z in top]
    for x, y in zip(edge, edge[1:] + edge[:1]):
        F += [(y, x, x + m), (y, x + m, y + m)]
    return orient(V, F)


def flip_x(g):
    V, F = g
    return V * A(-1, 1, 1), F[:, ::-1]


def normals(V, F, crease=38):
    """Smooth inside a surface, sharp at its edges. Returns new points, normals and faces."""
    key = np.round(V, 5)
    _, same = np.unique(key, axis=0, return_inverse=True)
    same = same.reshape(-1)
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    fn = np.cross(b - a, c - a)
    L = np.maximum(np.linalg.norm(fn, axis=1), 1e-15)
    fu = fn / L[:, None]
    corner = same[F].reshape(-1)
    face = np.repeat(np.arange(len(F)), 3)
    order = np.argsort(corner, kind="stable")
    cs, fs = corner[order], face[order]
    start = np.flatnonzero(np.r_[True, cs[1:] != cs[:-1]])
    size = np.diff(np.r_[start, len(cs)])
    N, lim = np.zeros((len(cs), 3)), math.cos(math.radians(crease))
    for k in np.unique(size):
        s = start[size == k]
        ids = s[:, None] + np.arange(k)
        f = fs[ids]
        dots = np.einsum("nik,njk->nij", fu[f], fu[f])
        N[order[ids]] = np.einsum("nij,njk->nik", (dots > lim).astype(float), fn[f])
    N /= np.maximum(np.linalg.norm(N, axis=1), 1e-15)[:, None]
    P = V[F.reshape(-1)]
    q = np.concatenate([np.round(P, 5), np.round(N * 127)], axis=1)
    _, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    return P[first], N[first], inv.reshape(-1, 3)


def write_glb(path, parts, mats, extras, name):
    """parts: id -> [(material, points, faces)]. One named node per part, so the viewer knows what was tapped."""
    blob, views, acc, meshes, nodes, seen = bytearray(), [], [], [], [], {}

    def put(arr, target, **kw):
        while len(blob) % 4:
            blob.append(0)
        views.append(dict(buffer=0, byteOffset=len(blob), byteLength=arr.nbytes, target=target, **({"byteStride": kw.pop("stride")} if "stride" in kw else {})))
        blob.extend(arr.tobytes())
        acc.append(dict(bufferView=len(views) - 1, **kw))
        return len(acc) - 1

    names, tris = list(mats), 0
    for pid, items in parts.items():
        prims = []
        for m in names:
            got = [(V, F) for k, V, F in items if k == m]
            if not got:
                continue
            Ps, Ns, Fs, at = [], [], [], 0
            for V, F in got:
                P, N, G = normals(V, F)
                Ps.append(P), Ns.append(N), Fs.append(G + at)
                at += len(P)
            P, N, F = np.concatenate(Ps).astype("<f4"), np.concatenate(Ns), np.concatenate(Fs)
            tris += len(F)
            n8 = np.zeros((len(N), 4), "i1")
            n8[:, :3] = np.round(N * 127)
            ix = F.reshape(-1).astype("<u2" if len(P) < 65535 else "<u4")
            prims.append(dict(attributes=dict(POSITION=put(P, 34962, componentType=5126, count=len(P), type="VEC3", min=P.min(0).tolist(), max=P.max(0).tolist()),
                                              NORMAL=put(n8, 34962, stride=4, componentType=5120, normalized=True, count=len(P), type="VEC3")),
                              indices=put(ix, 34963, componentType=5123 if ix.dtype == "<u2" else 5125, count=len(ix), type="SCALAR"), material=names.index(m)))
        meshes.append(dict(name=pid, primitives=prims))
        nodes.append(dict(name=pid, mesh=len(meshes) - 1))
    root = dict(name=name, children=list(range(len(nodes))), extras=extras)
    nodes.append(root)
    while len(blob) % 4:
        blob.append(0)
    M = []
    for k, (rgb, metal, rough, alpha) in mats.items():
        M.append(dict(name=k, pbrMetallicRoughness=dict(baseColorFactor=[*rgb, alpha], metallicFactor=metal, roughnessFactor=rough), doubleSided=alpha < 1, **({"alphaMode": "BLEND"} if alpha < 1 else {})))
    doc = dict(asset=dict(version="2.0", generator="spark-auto tools/build_demo_pickup.py", copyright="CC0 1.0"), extensionsUsed=["KHR_mesh_quantization"], extensionsRequired=["KHR_mesh_quantization"],
               scene=0, scenes=[dict(nodes=[len(nodes) - 1])], nodes=nodes, meshes=meshes, materials=M, accessors=acc, bufferViews=views, buffers=[dict(byteLength=len(blob))])
    j = json.dumps(doc, separators=(",", ":")).encode()
    j += b" " * (-len(j) % 4)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(j) + len(blob)) + struct.pack("<I4s", len(j), b"JSON") + j + struct.pack("<I4s", len(blob), b"BIN\0") + blob)
    return tris, len(blob) + len(j)
