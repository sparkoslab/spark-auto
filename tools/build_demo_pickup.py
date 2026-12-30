#!/usr/bin/env python3
"""Draws the made-up Demo Pickup from numbers and writes vehicles/demo-pickup/demo_pickup.glb. Needs numpy.

It is not a copy of any real truck: no scan, no photos, no maker's drawings, no badges. The model is CC0, do what you like with it.
Every part is its own named object. Those names are the part ids in vehicle.json.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mesh_kit import A, cyl, extrude, flip_x, helix, lathe, orient, rbox, rot, slab, spline, sweep, tube, unit, write_glb  # noqa: E402

#            color (linear)       metal rough alpha
MATS = {
    "paint": ((.045, .115, .185), .35, .30, 1), "paint_in": ((.030, .070, .110), .2, .55, 1), "black": ((.016, .017, .019), 0, .55, 1), "gloss": ((.010, .010, .012), .1, .20, 1),
    "chrome": ((.75, .77, .80), 1, .14, 1), "satin": ((.50, .52, .55), .95, .30, 1), "alu": ((.52, .53, .55), .85, .38, 1), "cast": ((.33, .34, .35), .7, .52, 1), "steel": ((.38, .39, .41), .9, .38, 1),
    "iron": ((.11, .105, .10), .55, .62, 1), "frame": ((.028, .029, .032), .3, .50, 1), "exhaust": ((.36, .31, .26), .85, .42, 1), "rubber": ((.013, .013, .014), 0, .78, 1), "tire": ((.016, .016, .017), 0, .86, 1),
    "plastic": ((.026, .027, .030), 0, .50, 1), "gray": ((.20, .21, .22), 0, .55, 1), "white": ((.70, .71, .68), 0, .42, 1), "red": ((.50, .018, .014), 0, .38, 1), "amber": ((.95, .24, .004), 0, .22, 1),
    "blue": ((.02, .16, .52), 0, .42, 1), "green": ((.03, .24, .12), 0, .45, 1), "yellow": ((.85, .52, .02), 0, .42, 1), "copper": ((.62, .27, .10), .9, .32, 1), "zinc": ((.58, .53, .38), .85, .38, 1),
    "cloth": ((.075, .080, .088), 0, .93, 1), "cloth2": ((.13, .14, .15), 0, .93, 1), "carpet": ((.022, .023, .026), 0, .97, 1), "dash": ((.045, .047, .052), 0, .72, 1), "screen": ((.015, .10, .15), .1, .15, 1),
    "lamp": ((.88, .93, .98), .3, .12, 1), "tail": ((.45, .008, .012), .1, .16, 1), "glass": ((.035, .050, .055), 0, .05, .36), "lens": ((.75, .82, .88), 0, .05, .16), "core": ((.22, .23, .25), .7, .5, 1),
}
P = {}


def add(pid, mat, *shapes):
    P.setdefault(pid, []).extend((mat, V, F) for V, F in shapes)


def both(pid, mat, *shapes):
    """The driver's side as drawn, and its mirror image for the passenger's side."""
    add(pid + "_l", mat, *shapes)
    add(pid + "_r", mat, *(flip_x(s) for s in shapes))


def pair(pid, mat, *shapes):
    add(pid, mat, *shapes, *(flip_x(s) for s in shapes))


ZF, ZR, RT, ARCH = 1.65, -1.70, .395, .50
sst = lambda a, b, t: (lambda u: u * u * (3 - 2 * u))(np.clip((np.asarray(t, float) - a) / (b - a), 0, 1))
rr = lambda w, h, r=.008: [(w / 2 - r, -h / 2), (w / 2, -h / 2 + r), (w / 2, h / 2 - r), (w / 2 - r, h / 2), (-w / 2 + r, h / 2), (-w / 2, h / 2 - r), (-w / 2, -h / 2 + r), (-w / 2 + r, -h / 2)]
arc = lambda cx, cy, r, a, b, n: [(cx + r * math.cos(math.radians(t)), cy + r * math.sin(math.radians(t))) for t in np.linspace(a, b, n)]


# ------------------------------------------------------------------ body
def W(z):
    return .945 - .055 * np.clip((z - 1.85) / .4, 0, 1) ** 2 - .018 * np.clip((-2.1 - z) / .6, 0, 1) ** 2


def side(y, z):
    """How far out the body side is at this height."""
    return W(z) - .030 * ((y - .84) / .36) ** 2 - .010 * sst(.93, .99, y) - .035 * np.clip((y - 1.05) / .08, 0, 1.2) ** 2


def nose(x):
    a = abs(x)
    return 2.50 - .045 * (a / .9) ** 2 - .30 * np.clip((a - .68) / .27, 0, 1.2) ** 2.4


def hood_y(x, z):
    return 1.140 - .070 * np.clip((z - 1.0) / 1.45, 0, 1) ** 2 - .030 * (abs(x) / .8) ** 2 + .016 * sst(.52, .44, abs(x))


def low(z, c, base=.50):
    d = abs(z - c)
    return max(base, RT + math.sqrt(ARCH ** 2 - d * d)) if d < ARCH - .001 else base


def zs(a, b, c, n=26):
    """Stations along a panel, packed close where the wheel opening starts."""
    q = list(np.linspace(a, b, n)) + [c + s * ARCH * k for s in (-1, 1) for k in (.86, .92, .96, .985, .998, 1.002)]
    return sorted(z for z in set(q) if min(a, b) - 1e-9 <= z <= max(a, b) + 1e-9)


def body():
    # hood: outer skin, inner frame
    G = [[A(x, hood_y(x, z) - .035 * np.clip((t - .93) / .07, 0, 1) ** 2, z) for x in np.linspace(-.79, .79, 41) for z in [1.03 + (nose(x) - .035 - 1.03) * t]] for t in np.r_[np.linspace(0, .92, 18), .94, .96, .98, 1]]
    add("hood", "paint", slab(G, -.010))
    for x0, x1 in ((-.72, -.62), (-.05, .05), (.62, .72), (-.40, -.33), (.33, .40)):
        add("hood", "paint_in", slab([[A(x, hood_y(x, z) - .014, z) for x in np.linspace(x0, x1, 4)] for z in np.linspace(1.10, 2.32, 12)], -.018))
    for z0, z1 in ((1.08, 1.16), (1.66, 1.72), (2.24, 2.33)):
        add("hood", "paint_in", slab([[A(x, hood_y(x, z) - .014, z) for x in np.linspace(-.72, .72, 24)] for z in np.linspace(z0, z1, 3)], -.020))
    add("hood", "steel", tube([(-.05, 1.030, 2.36), (-.05, .990, 2.36), (.05, .990, 2.36), (.05, 1.030, 2.36)], .005, 8, 3))
    pair("hood", "steel", rbox((.74, 1.075, 1.06), (.03, .05, .09), .006))
    # front fenders
    Z = zs(.998, 2.44, ZF, 32)
    G = []
    for z in Z:
        yl = low(z, ZF, .52) if z < 2.12 else .80
        row = [(side(y, z), y) for y in np.linspace(yl, 1.0, 9)]
        xs, x0, y0 = side(1.0, z), .797, hood_y(.797, z) - .004
        row += [(x0 + (xs - x0) * math.cos(a) ** .75, 1.0 + (y0 - 1.0) * math.sin(a) ** .75) for a in np.linspace(0, math.pi / 2, 9)[1:]]
        G.append([A(x, y, min(z, nose(x) - .012)) for x, y in row])
    both("front_fender", "paint", slab(G, .012))
    both("front_fender", "black", slab([[A(x, y - .012, z) for x in np.linspace(.74, .80, 3) for y in [hood_y(.79, z) - .03]] for z in np.linspace(1.05, 2.30, 10)], .01))
    flare = lambda c: [A(side(y, z) + .004, y, z) for z, y in [(c + ARCH * 1.0 * math.cos(t), RT + ARCH * 1.0 * math.sin(t)) for t in np.linspace(math.radians(12), math.radians(168), 30)]]
    for c, n in ((ZF, "front"), (ZR, "rear")):
        path, V = flare(c), []
        for q in path:
            d = unit(A(0, q[1] - RT, q[2] - c))
            V.append([q + d * a + A(b, 0, 0) for a, b in ((-.012, -.05), (-.014, .012), (.004, .030), (.036, .026), (.062, .002), (.055, -.02))])
        both(f"wheel_flare_{n}", "black", slab(V, .008))
        liner = [[A(x, RT + (ARCH - .02) * math.sin(t), c + (ARCH - .02) * math.cos(t)) for x in np.linspace(.60, .915, 4)] for t in np.linspace(math.radians(2), math.radians(178), 28)]
        both(f"wheel_liner_{n}", "black", slab(liner, .006))
    # nose: header, grille, lamps, bumper
    def shoulder(x):                                       # the top of the fender at its front end, so the header meets it
        k = (abs(x) - .797) / (side(1.0, 2.3) - .797)
        return 1.045 if k <= 0 else min(1.045, .985 + .075 * math.sin(math.acos(min(1, k) ** (1 / .75))) ** .75)
    add("grille_header", "paint", slab([[A(x, .982 + (max(.986, shoulder(x)) - .982) * t, nose(x) - .010 - .022 * t) for x in np.linspace(-.915, .915, 61)] for t in np.linspace(0, 1, 5)], -.012))
    ring = [(-.50, .775), (-.525, .80), (-.525, .955), (-.50, .980), (.50, .980), (.525, .955), (.525, .80), (.50, .775)]
    fine = [p for a, b in zip(ring, ring[1:] + ring[:1]) for p in [tuple(A(*a) + (A(*b) - A(*a)) * k) for k in np.linspace(0, 1, 13 if abs(a[0] - b[0]) > .5 else 2)[:-1]]]
    add("grille", "satin", sweep(rr(.030, .030, .007), [A(x, y, nose(x) + .002) for x, y in fine], (0, 0, 1), True))
    for y in (.823, .877, .931):
        add("grille", "gloss", sweep(rr(.026, .034, .007), [A(x, y, nose(x) - .008) for x in np.linspace(-.52, .52, 21)]))
    for x in np.linspace(-.44, .44, 9):
        add("grille", "black", rbox((x, .877, nose(x) - .028), (.012, .20, .02), .004))
    add("grille", "black", slab([[A(x, y, nose(x) - .05) for x in np.linspace(-.52, .52, 21)] for y in np.linspace(.78, .98, 5)], .006))
    lampface = lambda x0, x1, y0, y1, dz, n=14, m=7: [[A(x, y, nose(x) + dz) for x in np.linspace(x0, x1, n)] for y in np.linspace(y0, y1, m)]
    both("headlight", "black", slab(lampface(.545, .905, .792, .978, -.055), .02))
    both("headlight", "gloss", sweep(rr(.012, .05, .004), [A(x, y, nose(x) - .025) for x, y in [(x, .792) for x in np.linspace(.545, .905, 12)] + [(x, .978) for x in np.linspace(.905, .545, 12)]], (0, 0, 1), True))
    for x in (.625, .725):
        both("headlight", "chrome", lathe([(.012, -.03), (.046, -.012), (.050, .012), (.044, .012), (.038, -.002), (.012, -.012)], (x, .872, nose(x) - .022), (0, 0, 1), 28))
        both("headlight", "lamp", lathe([(0, -.012), (.034, -.010), (.026, .010), (.012, .018), (0, .020)], (x, .872, nose(x) - .020), (0, 0, 1), 24))
    both("headlight", "lamp", sweep(rr(.014, .012, .004), [A(x, .955, nose(x) - .010) for x in np.linspace(.56, .895, 16)]))
    both("headlight", "amber", sweep(rr(.014, .045, .004), [A(x, .845, nose(x) - .022) for x in np.linspace(.80, .895, 8)]))
    both("headlight", "lens", slab(lampface(.548, .912, .790, .980, .006, 18), .004))
    curve = lambda x1, dz, n=33: [A(x, 0, nose(x) + dz) for x in np.linspace(-x1, x1, n)]
    wrap = lambda x1, dz, back: [A(-x1 - .012, 0, back)] + curve(x1, dz) + [A(x1 + .012, 0, back)]
    add("front_bumper", "paint", sweep([(-.05, .575), (.020, .575), (.045, .60), (.050, .68), (.040, .755), (.015, .775), (-.05, .775)], wrap(.935, .0, 2.09)[::-1]))
    add("front_bumper", "black", sweep([(-.05, .44), (.0, .44), (.035, .475), (.040, .575), (-.05, .575)], wrap(.92, -.004, 2.14)[::-1]))
    add("front_bumper", "satin", slab([[A(x, y, nose(x) + .046 - (.50 - y) * 1.1) for x in np.linspace(-.36, .36, 15)] for y in np.linspace(.40, .52, 5)], .008))
    add("front_bumper", "gloss", sweep(rr(.012, .055, .004), [A(x, .635, nose(x) + .050) for x in np.linspace(-.40, .40, 21)]))
    both("fog_light", "gloss", lathe([(0, -.03), (.050, -.03), (.054, .012), (.044, .012), (.040, 0), (0, 0)], (.70, .515, nose(.70) + .030), (.25, 0, 1), 24))
    both("fog_light", "lamp", lathe([(0, 0), (.038, 0), (.030, .010), (0, .014)], (.70, .515, nose(.70) + .030), (.25, 0, 1), 24))
    pair("tow_hooks", "red", tube([(.42, .50, 2.40), (.42, .50, 2.50), (.42, .465, 2.545), (.42, .43, 2.50), (.42, .43, 2.42)], .011, 10, 5))
    add("bumper_beam", "steel", sweep(rr(.05, .11, .012), [A(x, .665, nose(x) - .09) for x in np.linspace(-.62, .62, 15)]))
    pair("bumper_beam", "steel", rbox((.42, .62, 2.28), (.08, .10, .22), .01))
    # cowl, windshield, wipers
    base = lambda x: 1.03 + .05 * (1 - (x / .8) ** 2)
    add("cowl", "black", slab([[A(x, 1.125 - .010 * t + .012 * (1 - (x / .8) ** 2), base(x) - .02 - .10 * t) for x in np.linspace(-.80, .80, 25)] for t in np.linspace(0, 1, 4)], -.012))
    for i in range(-6, 7):
        add("cowl", "gloss", rbox((i * .10, 1.137, .985 + .05 * (1 - (i / 8) ** 2)), (.075, .006, .012), .002))
    ws = lambda s, t: A(s * (.795 - .150 * t), 1.128 + .585 * t + .012 * (1 - s * s), base(s * .8) - .10 - (.735 + .02 * (1 - s * s)) * t + .035 * (1 - s * s) * math.sin(math.pi * t) * .4)
    add("windshield", "glass", slab([[ws(s, t) for s in np.linspace(-1, 1, 25)] for t in np.linspace(0, 1, 13)], .006))
    add("windshield", "gloss", slab([[ws(s, t) + A(0, -.002, -.004) for s in np.linspace(-1, 1, 25)] for t in np.linspace(.93, 1, 3)], .003), slab([[ws(s, t) + A(0, -.002, -.004) for s in np.linspace(-1, 1, 25)] for t in np.linspace(0, .06, 3)], .003))
    for s0, s1 in ((-.02, -.80), (.80, .06)):
        a, b = ws(s0, .015) + A(0, .02, .015), ws(s1, .13) + A(0, .012, .014)
        add("wipers", "gloss", tube([a + A(0, -.02, .01), a, (a + b) / 2 + A(0, .012, .01), b], .006, 8, 5), sweep(rr(.008, .014, .002), [ws(s0 + (s1 - s0) * k, .05 + .09 * k) + A(0, .008, .008) for k in np.linspace(.02, 1.0, 12)]))
    # cab: pillars, roof, rear wall, floor
    gx = lambda y: .900 - .225 * np.clip((y - 1.10) / .62, 0, 1.1) ** 1.25
    rail = [(.885, 1.13), (.60, 1.36), (.33, 1.575), (.16, 1.690), (-.02, 1.722), (-.45, 1.728), (-.80, 1.712), (-.93, 1.66), (-.99, 1.45), (-1.025, 1.13)]
    path = [A(gx(y) - .016, y, z) for z, y in spline(rail, 6)]
    pair("cab_shell", "paint", sweep([(-.045, -.03), (.045, -.03), (.052, .0), (.040, .022), (-.030, .026), (-.052, .0)], path, (1, .35, 0)))
    pair("cab_shell", "gloss", slab([[A(gx(y) - .014, y, z) for z in np.linspace(-.185, -.075, 3)] for y in np.linspace(1.12, 1.70, 8)], .03))
    pair("cab_shell", "paint", slab([[A(side(y, z) - .015, y, z) for z in np.linspace(-1.045, -.955, 3)] for y in np.linspace(.52, 1.13, 8)], .03), slab([[A(side(.52, z) - .004 - .035 * t * t, .512 - .085 * t, z) for z in np.linspace(-1.04, 1.03, 14)] for t in np.linspace(0, 1, 5)], -.03))
    add("cab_shell", "paint_in", slab([[A(x, y, -1.035) for x in np.linspace(-.87, .87, 9)] for y in np.linspace(.50, 1.13, 5)], .02))
    pair("cab_shell", "paint", slab([[A(x, y, -1.030 + .085 * (y - 1.13) / .57) for x in [(.60 - .06 * (y - 1.13) / .57) + (gx(y) - .02 - (.60 - .06 * (y - 1.13) / .57)) * t for t in np.linspace(0, 1, 4)]] for y in np.linspace(1.12, 1.71, 8)], .02))
    add("cab_shell", "paint", slab([[A(x, y, -1.030 + .085 * (y - 1.13) / .57) for x in np.linspace(-.56, .56, 9)] for y in np.linspace(1.62, 1.73, 4)], .02))
    rf = lambda s, t: A(s * .665, 1.722 + .052 * (1 - s ** 4) * (.35 + .65 * math.sin(math.pi * min(1, .12 + t * .86)) ** .5), .212 + .03 * (1 - s * s) - (1.172 + .03 * (1 - s * s)) * t)
    add("roof", "paint", slab([[rf(s, t) for s in np.linspace(-1, 1, 33)] for t in np.linspace(0, 1, 25)], .018))
    for x in (-.42, -.21, .21, .42):
        add("roof", "paint", slab([[rf(x / .665 + d, t) + A(0, .006 * (1 - (d / .03) ** 2), 0) for d in np.linspace(-.03, .03, 5)] for t in np.linspace(.12, .90, 14)], .004))
    add("headliner", "cloth2", slab([[rf(s, t) - A(0, .035, 0) for s in np.linspace(-.93, .93, 17)] for t in np.linspace(.05, .95, 12)], .012))
    rw = [(-.575, 1.165), (.575, 1.165), (.530, 1.615), (-.530, 1.615)]
    add("rear_window", "glass", extrude(rw, .006, lambda a, b, c: A(a, b, -1.034 + .085 * (b - 1.13) / .57 + c)))
    add("rear_window", "gloss", sweep(rr(.028, .020, .005), [A(x, y, -1.040 + .085 * (y - 1.13) / .57) for x, y in rw], (0, 0, 1), True))
    pair("rear_window", "gloss", rbox((.19, 1.39, -1.0), (.020, .45, .016), .004))
    add("high_brake_light", "tail", rbox((0, 1.735, -.985), (.30, .022, .03), .006))
    # doors: skin, window frame, glass, handle
    for n, z1, z0, win in (("front", .990, -.125, [(.835, 1.145), (.34, 1.515), (.13, 1.648), (.02, 1.672), (-.085, 1.676), (-.085, 1.145)]),
                           ("rear", -.135, -.960, [(-.175, 1.145), (-.175, 1.676), (-.55, 1.676), (-.79, 1.655), (-.875, 1.59), (-.925, 1.36), (-.935, 1.145)])):
        both(f"{n}_door", "paint", slab([[A(side(y, z), y, z) for z in np.linspace(z0, z1, 15)] for y in np.linspace(.515, 1.125, 19)], .012))
        both(f"{n}_door", "dash", slab([[A(side(y, z) - .075, y, z) for z in np.linspace(z0 + .03, z1 - .05, 9)] for y in np.linspace(.56, 1.12, 7)], .03))
        both(f"{n}_door", "gloss", sweep(rr(.030, .026, .006), [A(gx(y) + .004, y, z) for z, y in win], (1, 0, 0), True))
        both(f"{n}_door", "gloss", sweep(rr(.018, .026, .004), [A(side(1.125, z) + .003, 1.130, z) for z in np.linspace(z0 + .01, z1 - .07, 14)], (1, 0, 0)))
        both(f"{n}_window", "glass", extrude(win, .005, lambda a, b, c: A(gx(b) - .006 - c, b, a)))
        zh = z0 + .13
        both(f"{n}_door", "gloss", tube([(side(1.0, zh) - .004, .992, zh - .075), (side(1.0, zh) + .024, 1.0, zh - .055), (side(1.0, zh) + .028, 1.0, zh + .045), (side(1.0, zh) - .004, .992, zh + .07)], .0105, 10, 5))
        both(f"{n}_door", "dash", rbox((side(.9, (z0 + z1) / 2) - .135, .90, (z0 + z1) / 2), (.075, .055, (z1 - z0) * .62), .02))
    both("mirror", "gloss", rbox((1.055, 1.205, .70), (.20, .155, .085), .038, 4, rot("y", 10)), tube([(.90, 1.135, .74), (.95, 1.155, .735), (1.0, 1.18, .72)], .020, 10, 4))
    both("mirror", "chrome", rbox((1.055, 1.205, .660), (.165, .120, .012), .005, 2, rot("y", 10)))
    pair("side_steps", "black", tube([(.80, .40, .98), (.925, .395, .93), (.94, .392, .60), (.94, .392, -.65), (.925, .395, -.98), (.80, .40, -1.03)], .038, 14, 6))
    pair("side_steps", "satin", rbox((.948, .428, .42), (.075, .012, .40), .005), rbox((.948, .428, -.52), (.075, .012, .40), .005))
    pair("side_steps", "black", *(cyl((.46, .47, z), (.93, .40, z), .014, 10) for z in (.72, 0, -.72)))
    # bed
    Z = zs(-1.065, -2.60, ZR, 30)
    both("bed_side", "paint", slab([[A(side(y, z), y, z) for y in np.linspace(low(z, ZR, .52), 1.05, 10)] + [A(.855 + (side(1.05, z) - .855) * math.cos(a) ** .7, 1.05 + .095 * math.sin(a) ** .7, z) for a in np.linspace(0, math.pi / 2, 7)[1:]] for z in Z], -.012))
    both("bed_side", "paint_in", slab([[A(.795, y, z) for z in np.linspace(-1.08, -2.62, 12)] for y in np.linspace(.70, 1.13, 5)], .012))
    pair("bed_rails", "black", sweep(rr(.085, .022, .008), [A(.855, 1.153, z) for z in np.linspace(-1.07, -2.64, 8)]))
    add("bed_rails", "black", sweep(rr(.05, .022, .008), [A(x, 1.150, -1.085) for x in np.linspace(-.83, .83, 5)]))
    add("bed_floor", "black", slab([[A(x, .705 + .010 * (1 if int((x + .9) / .058) % 2 else 0), z) for x in np.arange(-.79, .7901, .0145)] for z in (-1.09, -2.63)], .02))
    pair("bed_floor", "black", slab([[A(x, max(.705, RT + (ARCH + .03) * math.sin(t)), ZR + (ARCH + .03) * math.cos(t)) for x in (.62, .70, .79)] for t in np.linspace(math.radians(30), math.radians(150), 18)], .012),
         slab([[A(.62, .70 + (max(.705, RT + (ARCH + .03) * math.sin(t)) - .70) * k, ZR + (ARCH + .03) * math.cos(t)) for k in (0, .5, 1)] for t in np.linspace(math.radians(36), math.radians(144), 16)], .012))
    add("bed_floor", "paint_in", slab([[A(x, y, -1.085) for x in np.linspace(-.80, .80, 5)] for y in np.linspace(.70, 1.14, 4)], .015))
    pair("bed_floor", "steel", *(tube([(.785, .83, z - .02), (.760, .83, z - .015), (.760, .83, z + .015), (.785, .83, z + .02)], .005, 8, 3) for z in (-1.22, -2.50)))
    tg = lambda dz, x1, y0, y1: [[A(x, y, -2.662 + dz - .012 * (1 - ((y - .92) / .24) ** 2)) for x in np.linspace(-x1, x1, 21)] for y in np.linspace(y0, y1, 9)]
    add("tailgate", "paint", slab(tg(0, .762, .695, 1.135), .012), slab(tg(-.010, .62, .76, .96), .010))
    add("tailgate", "paint_in", slab(tg(.055, .762, .695, 1.13), .012))
    add("tailgate", "black", sweep(rr(.075, .022, .008), [A(x, 1.145, -2.640) for x in np.linspace(-.765, .765, 5)], (0, 1, 0)), rbox((0, 1.055, -2.683), (.26, .075, .022), .010), rbox((0, 1.050, -2.692), (.19, .035, .012), .005))
    both("tail_light", "gloss", rbox((.862, .935, -2.632), (.150, .400, .095), .028, 3))
    both("tail_light", "tail", rbox((.866, 1.035, -2.640), (.146, .170, .096), .026, 3), rbox((.866, .800, -2.640), (.146, .095, .096), .026, 3))
    both("tail_light", "lamp", rbox((.866, .900, -2.642), (.138, .070, .096), .018, 3))
    add("rear_bumper", "satin", sweep([(-.05, .50), (.015, .50), (.04, .53), (.04, .645), (.02, .665), (-.05, .665)], [A(-.905, 0, -2.40), A(-.905, 0, -2.62), A(-.86, 0, -2.715), A(-.5, 0, -2.735), A(0, 0, -2.74), A(.5, 0, -2.735), A(.86, 0, -2.715), A(.905, 0, -2.62), A(.905, 0, -2.40)]))
    add("rear_bumper", "black", rbox((0, .668, -2.715), (1.50, .016, .115), .006), rbox((0, .585, -2.785), (.42, .11, .014), .006))
    add("hitch", "frame", rbox((0, .465, -2.42), (.86, .065, .065), .01), rbox((0, .465, -2.60), (.076, .076, .32), .008))
    add("hitch", "gloss", rbox((0, .465, -2.764), (.056, .056, .012), .003))
    add("fuel_door", "paint", lathe([(0, 0), (.078, 0), (.082, .003), (.082, .006), (.076, .009), (0, .009)], (side(.94, -1.18) - .001, .945, -1.185), (1, .10, 0), 32))


# ------------------------------------------------------------------ wheels, brakes, suspension, frame
def wheel(pid, x, z, s):
    out = lambda g: (g[0] * A(s, 1, 1) + A(x, RT, z), g[1] if s > 0 else g[1][:, ::-1])
    add(pid, "tire", out(lathe([(.232, -.108), (.250, -.122), (.300, -.134), (.350, -.130), (.380, -.112), (.388, -.09), (.390, 0), (.388, .09), (.380, .112), (.350, .130), (.300, .134), (.250, .122), (.232, .108)], seg=56, closed=True)))
    for i in range(36):
        a = 2 * math.pi * i / 36
        for dx, w, t in ((-.085, .062, 0), (-.028, .044, .5), (.028, .044, 0), (.085, .062, .5)):
            b = a + t * 2 * math.pi / 36
            add(pid, "tire", out(rbox((dx, .392 * math.cos(b), .392 * math.sin(b)), (w, .018, .046), .004, 1, rot("x", math.degrees(b)))))
    add(pid, "gloss", out(lathe([(.236, -.112), (.240, -.098), (.215, -.085), (.205, 0), (.212, .070), (.206, .070), (.193, 0), (.203, -.085), (.226, -.110)], seg=56, closed=True)))
    add(pid, "satin", out(lathe([(.212, .068), (.236, .096), (.240, .112), (.230, .116), (.220, .102), (.200, .074)], seg=56, closed=True)))
    spoke = [(-.030, .050), (.030, .050), (.019, .110), (.024, .165), (.048, .209), (-.048, .209), (-.024, .165), (-.019, .110)]
    for i in range(6):
        R = rot("x", 60 * i)
        add(pid, "satin", out(extrude(spoke, .026, lambda a, b, c: R @ A(.046 + c + .022 * (1 - b / .216), b, a), .005)))
    add(pid, "satin", out(lathe([(0, .020), (.078, .020), (.082, .060), (.070, .094), (.040, .098), (0, .098)], seg=36)))
    add(pid, "gloss", out(lathe([(0, .09), (.034, .098), (.032, .110), (.022, .114), (0, .115)], seg=28)))
    add(pid, "chrome", *(out(cyl((.086, .057 * math.cos(math.radians(60 * i + 30)), .057 * math.sin(math.radians(60 * i + 30))), (.108, .057 * math.cos(math.radians(60 * i + 30)), .057 * math.sin(math.radians(60 * i + 30))), .0095, 6)) for i in range(6)))


def corner(z, tag):
    """One brake: rotor, hub, caliper, pads, hose."""
    x = .755
    both(f"brake_rotor_{tag}", "steel", lathe([(.085, -.012), (.158, -.012), (.158, -.003), (.085, -.003)], (x, RT, z), seg=48, closed=True), lathe([(.085, .003), (.158, .003), (.158, .012), (.085, .012)], (x, RT, z), seg=48, closed=True),
         lathe([(.030, .012), (.088, .012), (.088, .040), (.030, .040)], (x, RT, z), seg=36, closed=True))
    both(f"brake_rotor_{tag}", "iron", *(rbox((x, RT + .125 * math.cos(a), z + .125 * math.sin(a)), (.007, .058, .006), .001, 1, rot("x", math.degrees(a))) for a in np.arange(24) * math.pi / 12))
    k = -1 if tag == "front" else 1                       # calipers sit behind the front axle and ahead of the rear one
    ar = [(RT + r * math.sin(t), z + k * r * math.cos(t)) for r, ts in ((.180, np.linspace(-.42, .62, 9)), (.112, np.linspace(.62, -.42, 9))) for t in ts]
    both(f"brake_caliper_{tag}", "red", extrude(ar, .038, lambda a, b, c: A(x + .024 + c, a, b), .006), extrude(ar, .048, lambda a, b, c: A(x - .070 + c, a, b), .008), extrude([(RT + r * math.sin(t), z + k * r * math.cos(t)) for r, ts in ((.190, np.linspace(-.25, .45, 7)), (.168, np.linspace(.45, -.25, 7))) for t in ts], .13, lambda a, b, c: A(x - .069 + c, a, b), .005))
    both(f"brake_caliper_{tag}", "zinc", *(cyl((x - .085, RT + .148 * math.sin(t), z + k * .148 * math.cos(t)), (x - .064, RT + .148 * math.sin(t), z + k * .148 * math.cos(t)), .010, 6) for t in (-.30, .50)))
    pad = [(RT + r * math.sin(t), z + k * r * math.cos(t)) for r, ts in ((.155, np.linspace(-.34, .54, 8)), (.105, np.linspace(.54, -.34, 8))) for t in ts]
    both(f"brake_pads_{tag}", "iron", extrude(pad, .009, lambda a, b, c: A(x + .0125 + c, a, b), .001), extrude(pad, .009, lambda a, b, c: A(x - .0215 + c, a, b), .001))
    both(f"brake_pads_{tag}", "copper", extrude(pad, .0045, lambda a, b, c: A(x + .0215 + c, a, b)), extrude(pad, .0045, lambda a, b, c: A(x - .026 + c, a, b)))
    both(f"brake_hose_{tag}", "rubber", tube([(x - .075, RT + .05, z + k * .150), (x - .13, RT + .06, z + k * .20), (x - .20, RT + .16, z + k * .17), (.50, RT + .20, z + k * .10)], .0065, 8, 7))
    both(f"wheel_hub_{tag}", "cast", lathe([(0, -.075), (.052, -.075), (.056, -.02), (.076, -.010), (.076, .040), (.030, .046), (0, .046)], (x, RT, z), seg=32))
    both(f"wheel_hub_{tag}", "chrome", *(cyl((x + .038, RT + .057 * math.cos(math.radians(60 * i + 30)), z + .057 * math.sin(math.radians(60 * i + 30))), (x + .088, RT + .057 * math.cos(math.radians(60 * i + 30)), z + .057 * math.sin(math.radians(60 * i + 30))), .0062, 8) for i in range(6)))


def chassis():
    for t, x, z, s in (("fl", .835, ZF, 1), ("fr", -.835, ZF, -1), ("rl", .835, ZR, 1), ("rr", -.835, ZR, -1)):
        wheel(f"wheel_{t}", x, z, s)
    add("spare_tire", "tire", lathe([(.232, -.08), (.300, -.105), (.365, -.10), (.380, -.07), (.382, 0), (.380, .07), (.365, .10), (.300, .105), (.232, .08)], (0, .545, -2.17), (0, 1, 0), 44, True))
    add("spare_tire", "iron", lathe([(.234, -.08), (.205, -.06), (.200, .02), (.12, .03), (.05, .02), (.05, .035), (.12, .045), (.215, .035), (.234, .08)], (0, .545, -2.17), (0, 1, 0), 44, True))
    corner(ZF, "front"), corner(ZR, "rear")
    rail = [(.40, .56, 2.36), (.41, .56, 2.05), (.43, .55, 1.65), (.45, .52, 1.15), (.47, .49, .75), (.48, .485, -.60), (.48, .50, -1.0), (.475, .60, -1.40), (.475, .635, -1.75), (.475, .60, -2.15), (.475, .575, -2.60)]
    pair("frame", "frame", sweep(rr(.065, .125, .012), spline(rail, 5)))
    for z, y, h in ((2.24, .52, .07), (1.00, .45, .06), (.42, .43, .06), (-.42, .50, .08), (-1.16, .56, .08), (-2.52, .59, .09)):
        add("frame", "frame", rbox((0, y, z), (.92, h, .075), .014))
    pair("frame", "frame", *(rbox((.56, .55, z), (.13, .035, .09), .008) for z in (.90, .10, -.92)))
    pair("frame", "rubber", *(cyl((.60, .565, z), (.60, .60, z), .038, 16) for z in (.90, .10, -.92)))
    arm = lambda y, w, a: sweep(rr(w, .034, .010), spline(a, 6))
    both("lower_control_arm", "frame", arm(.34, .052, [(.40, .375, ZF + .22), (.55, .350, ZF + .12), (.735, .300, ZF)]), arm(.34, .052, [(.40, .375, ZF - .24), (.55, .350, ZF - .12), (.735, .300, ZF)]), rbox((.56, .345, ZF), (.10, .022, .24), .008))
    both("lower_control_arm", "rubber", *(cyl((.385, .378, ZF + d - .035), (.385, .378, ZF + d + .035), .028, 16) for d in (.22, -.24)))
    both("upper_control_arm", "frame", arm(.6, .030, [(.46, .640, ZF + .13), (.58, .640, ZF + .09), (.695, .595, ZF)]), arm(.6, .030, [(.46, .640, ZF - .13), (.58, .640, ZF - .09), (.695, .595, ZF)]))
    both("upper_control_arm", "rubber", *(cyl((.455, .640, ZF + d - .03), (.455, .640, ZF + d + .03), .023, 14) for d in (.13, -.13)))
    both("ball_joints", "zinc", lathe([(0, -.03), (.026, -.026), (.030, 0), (.022, .022), (.010, .03), (.010, .06), (0, .06)], (.735, .295, ZF), (0, 1, 0), 20), lathe([(0, .03), (.022, .026), (.026, 0), (.018, -.02), (.009, -.03), (.009, -.055), (0, -.055)], (.697, .600, ZF), (0, 1, 0), 20))
    both("steering_knuckle", "cast", tube([(.735, .325, ZF), (.700, .36, ZF), (.682, RT, ZF), (.680, .48, ZF), (.695, .570, ZF)], lambda t: .034 - .010 * t, 12, 5), lathe([(0, -.03), (.055, -.03), (.055, .02), (0, .02)], (.690, RT, ZF), seg=24), tube([(.69, .36, ZF), (.69, .35, ZF + .08), (.68, .345, ZF + .155)], .017, 10, 4))
    both("front_coilover", "satin", cyl((.590, .365, ZF), (.545, .60, ZF), .027, 18), cyl((.545, .60, ZF), (.528, .69, ZF), .012, 12))
    both("front_coilover", "blue", helix((.578, .43, ZF), (.532, .675, ZF), .058, .0085, 6.5))
    both("front_coilover", "frame", cyl((.531, .675, ZF), (.526, .70, ZF), .072, 24), cyl((.580, .418, ZF), (.577, .432, ZF), .068, 24))
    add("sway_bar", "steel", tube([(-.62, .37, ZF + .12), (-.60, .42, ZF + .33), (-.50, .455, ZF + .42), (0, .46, ZF + .43), (.50, .455, ZF + .42), (.60, .42, ZF + .33), (.62, .37, ZF + .12)], .014, 12, 7))
    pair("sway_bar", "zinc", cyl((.62, .37, ZF + .12), (.63, .31, ZF + .10), .008, 10))
    add("steering_rack", "cast", cyl((-.36, .405, ZF + .175), (.36, .405, ZF + .175), .028, 20), lathe([(0, -.05), (.036, -.05), (.036, .05), (0, .05)], (.22, .42, ZF + .175), (.1, 1, -.3), 18))
    pair("steering_rack", "rubber", lathe([(.020, 0)] + [(.032 if i % 2 else .024, .012 * i) for i in range(1, 11)] + [(.014, .13)], (.36, .405, ZF + .175), seg=18))
    both("tie_rod", "steel", cyl((.47, .400, ZF + .175), (.665, .352, ZF + .158), .0085, 12), lathe([(0, -.022), (.018, -.018), (.020, .006), (.010, .022), (0, .022)], (.675, .350, ZF + .157), (0, 1, 0), 16))
    add("steering_shaft", "steel", cyl((.235, .465, ZF + .165), (.33, .62, 1.30), .011, 12), cyl((.33, .62, 1.30), (.38, .90, .96), .011, 12), rbox((.33, .62, 1.30), (.035, .035, .05), .008))
    # rear axle
    add("rear_axle", "iron", cyl((-.69, RT, ZR), (.69, RT, ZR), .040, 20), lathe([(0, -.13), (.08, -.12), (.135, -.06), (.150, 0), (.140, .05), (.085, .10), (.062, .20), (.055, .235), (0, .235)], (.03, RT, ZR), (0, 0, 1), 32))
    add("rear_axle", "zinc", *(cyl((.03 + .128 * math.cos(a), RT + .128 * math.sin(a), ZR - .088), (.03 + .128 * math.cos(a), RT + .128 * math.sin(a), ZR - .066), .0085, 6) for a in np.arange(10) * math.pi / 5))
    add("rear_axle", "cast", lathe([(0, -.135), (.075, -.130), (.128, -.076), (.142, -.066), (.142, -.054), (0, -.054)], (.03, RT, ZR), (0, 0, 1), 30))
    for i, L in enumerate((.66, .50, .36, .20)):
        both("leaf_spring", "frame", sweep(rr(.062, .010, .003), [A(.575, .470 - .0125 * i + .115 * (u * .66 / .66) ** 2 * (L / .66) ** 2, ZR + u * L) for u in np.linspace(-1, 1, 21)]))
    both("leaf_spring", "zinc", *(tube([(.575 + s * .038, .40, ZR + d), (.575 + s * .038, .47, ZR + d), (.575 + s * .038, .50, ZR + d)], .007, 8, 2) for s in (-1, 1) for d in (-.055, .055)))
    both("leaf_spring", "frame", rbox((.575, .492, ZR), (.095, .014, .14), .004), rbox((.54, .60, ZR + .67), (.05, .09, .07), .01), rbox((.575, .62, ZR - .665), (.022, .10, .035), .006))
    both("rear_shock", "satin", cyl((.40, .345, ZR - .09), (.36, .52, ZR + .10), .024, 16))
    both("rear_shock", "blue", cyl((.362, .51, ZR + .09), (.335, .625, ZR + .215), .031, 18))
    add("driveshaft", "satin", cyl((0, .545, .36), (.03, .43, ZR + .32), .036, 24))
    add("driveshaft", "iron", rbox((0, .548, .40), (.075, .05, .07), .014), rbox((.03, .418, ZR + .275), (.075, .05, .07), .014), cyl((0, .55, .43), (0, .56, .52), .027, 16))
    add("transmission", "cast", lathe([(0, 0), (.150, 0), (.165, .02), (.158, .05), (.125, .16), (.112, .30), (.108, .52), (.075, .62), (.062, .74), (.050, .80), (0, .80)], (0, .615, 1.245), (0, -.075, -1), 32))
    add("transmission", "cast", *(lathe([(.105, 0), (.122, 0), (.122, .010), (.105, .010)], (0, .615 - .075 * d, 1.245 - d), (0, -.075, -1), 32, True) for d in (.20, .27, .34, .41, .48)))
    add("transmission", "zinc", *(cyl((.155 * math.cos(a), .615 + .155 * math.sin(a), 1.19), (.155 * math.cos(a), .615 + .155 * math.sin(a), 1.215), .009, 6) for a in np.arange(10) * math.pi / 5 + .2))
    add("transmission_pan", "gloss", rbox((0, .468, .90), (.25, .055, .34), .014), rbox((0, .500, .90), (.29, .012, .38), .005))
    add("transmission_pan", "zinc", *(cyl((sx * .132, .488, z), (sx * .132, .498, z), .007, 6) for sx in (-1, 1) for z in np.linspace(.74, 1.06, 5)), cyl((.05, .430, .80), (.05, .442, .80), .012, 6))
    add("transmission_mount", "rubber", rbox((0, .492, .47), (.12, .045, .07), .012))
    add("skid_plate", "frame", slab([[A(x, .365 + .10 * np.clip((z - 1.95) / .33, 0, 1) ** 1.4, z) for x in np.linspace(-.30, .30, 7)] for z in np.linspace(1.42, 2.28, 12)], .005))


# ------------------------------------------------------------------ engine and what bolts to it
CY = .615
bank = lambda s, d, z, off=0.: A(s * (math.sin(math.radians(30)) * d + math.cos(math.radians(30)) * off), CY + math.cos(math.radians(30)) * d - math.sin(math.radians(30)) * off, z)
CYL = (1.365, 1.505, 1.645)


def engine():
    sec = [(-.135, -.06), (-.150, .02), (-.245, .175), (-.140, .245), (0, .150), (.140, .245), (.245, .175), (.150, .02), (.135, -.06)]
    add("engine_block", "cast", extrude(sec, .50, lambda a, b, c: A(a, CY + b, 1.255 + c), .008))
    for z in CYL:
        pair("engine_block", "cast", rbox(bank(1, .15, z, .078), (.03, .11, .085), .012, 2, rot("z", -30)))
    pair("engine_mounts", "iron", rbox((.215, .60, 1.52), (.10, .09, .13), .014))
    pair("engine_mounts", "rubber", cyl((.29, .575, 1.52), (.36, .555, 1.52), .045, 20))
    add("oil_pan", "gloss", rbox((0, .535, 1.505), (.27, .035, .50), .008), rbox((0, .475, 1.60), (.23, .115, .28), .025))
    add("oil_pan", "zinc", *(cyl((s * .124, .508, z), (s * .124, .519, z), .007, 6) for s in (-1, 1) for z in np.linspace(1.29, 1.72, 6)))
    add("oil_drain_plug", "copper", cyl((0, .475, 1.455), (0, .475, 1.464), .016, 20))
    add("oil_drain_plug", "zinc", cyl((0, .475, 1.434), (0, .475, 1.457), .012, 6))
    add("oil_filter", "blue", lathe([(0, 0), (.028, .0), (.038, .008), (.039, .075), (.043, .080), (.043, .094), (0, .094)], (.255, .500, 1.66), (-.55, .55, 0), 28))
    for s, side_ in ((1, "l"), (-1, "r")):
        R = rot("z", -30 * s)
        hd = lambda d, off, w, h, L, r, z=1.505: rbox(bank(s, d, z, off), (w, h, L), r, 2, R)
        add(f"cylinder_head_{side_}", "alu", hd(.285, 0, .185, .115, .47, .010))
        add(f"cylinder_head_{side_}", "steel", hd(.225, 0, .190, .006, .475, .002))
        add(f"valve_cover_{side_}", "black", hd(.362, 0, .165, .050, .455, .018), hd(.341, 0, .182, .010, .470, .004))
        add(f"valve_cover_{side_}", "black", *(hd(.390, 0, .120, .008, .014, .003, z) for z in np.linspace(1.31, 1.70, 7)))
        add(f"valve_cover_{side_}", "zinc", *(cyl(bank(s, .345, z, o), bank(s, .356, z, o), .0065, 6) for o in (-.084, .084) for z in np.linspace(1.31, 1.70, 4)))
        for i, z in enumerate(CYL):
            n = 2 * i + (1 if s > 0 else 2)
            add(f"coil_{n}", "plastic", hd(.400, 0, .050, .036, .036, .008, z), hd(.404, -.034, .030, .024, .026, .005, z))
            add(f"coil_{n}", "gray", hd(.404, -.052, .014, .022, .024, .004, z))
            add(f"coil_{n}", "zinc", cyl(bank(s, .410, z, .032), bank(s, .420, z, .032), .006, 6))
            add(f"spark_plug_{n}", "white", cyl(bank(s, .245, z), bank(s, .305, z), .0075, 14))
            add(f"spark_plug_{n}", "zinc", cyl(bank(s, .222, z), bank(s, .248, z), .0105, 6), cyl(bank(s, .190, z), bank(s, .222, z), .0062, 12))
            add(f"injector_{n}", "green", cyl(bank(s, .322, z + .045, -.105), bank(s, .355, z + .045, -.118), .011, 12))
            add(f"injector_{n}", "steel", cyl(bank(s, .285, z + .045, -.090), bank(s, .324, z + .045, -.106), .007, 12))
        add("fuel_rail", "satin", sweep(rr(.022, .022, .006), [bank(s, .372, z, -.124) for z in (1.30, 1.75)]))
        add(f"exhaust_manifold_{side_}", "exhaust", *(tube([bank(s, .272, z, .095), bank(s, .262, z, .135), bank(s, .175, z - .03, .168), bank(s, .07, 1.31 + (z - 1.36) * .25, .155)], .0195, 12, 5) for z in CYL), cyl(bank(s, .085, 1.36, .157), bank(s, .0, 1.25, .13), .036, 20), hd(.272, .096, .010, .062, .44, .003))
        add(f"camshaft_sensor_{side_}", "plastic", cyl(bank(s, .335, 1.735, .05), bank(s, .385, 1.735, .05), .011, 12), hd(.392, .062, .034, .020, .022, .004, 1.735))
    add("intake_manifold", "plastic", rbox((0, .955, 1.50), (.215, .080, .43), .026, 3))
    for z in CYL:
        pair("intake_manifold", "plastic", tube([(.085, .975, z + .02), (.135, .960, z + .025), (.120, .895, z + .03), (.088, .845, z + .03)], .024, 12, 5))
    add("intake_manifold", "black", *(rbox((0, .998, z), (.18, .010, .014), .003) for z in np.linspace(1.34, 1.66, 7)))
    add("throttle_body", "alu", lathe([(0, -.02), (.047, -.02), (.047, .055), (.043, .062), (.036, .062), (.036, .02), (0, .02)], (0, .955, 1.735), (0, 0, 1), 28))
    add("throttle_body", "plastic", rbox((.066, .950, 1.765), (.050, .070, .055), .010))
    add("throttle_body", "copper", lathe([(0, 0), (.0355, 0), (.0355, .003), (0, .003)], (0, .955, 1.765), (0, .45, 1), 24))
    add("engine_cover", "plastic", slab([[A(x, 1.042 - .022 * (abs(x) / .245) ** 2.6 - .012 * (abs(z - 1.50) / .25) ** 4, z) for x in np.linspace(-.245, .245, 25)] for z in np.linspace(1.265, 1.735, 19)], .012))
    for x in (-.17, -.13, .13, .17):
        add("engine_cover", "gloss", rbox((x, 1.036, 1.50), (.014, .010, .34), .004))
    add("engine_cover", "satin", rbox((0, 1.043, 1.56), (.17, .006, .05), .003))
    pair("engine_cover", "zinc", *(cyl((.20, 1.022, z), (.20, 1.034, z), .010, 12) for z in (1.32, 1.68)))
    add("oil_cap", "yellow", lathe([(0, 0), (.022, 0), (.022, .018), (.030, .020), (.030, .036), (.026, .040), (0, .040)], bank(1, .385, 1.705, -.03), (.5, .866, 0), 24))
    add("dipstick", "yellow", tube([(-.292, .985, 1.60), (-.292, 1.005, 1.58), (-.292, 1.018, 1.60), (-.292, 1.005, 1.62), (-.292, .985, 1.60)], .0045, 8, 5), cyl((-.292, .975, 1.60), (-.292, .99, 1.60), .007, 10))
    add("dipstick", "steel", tube([(-.292, .978, 1.60), (-.288, .85, 1.60), (-.24, .68, 1.62), (-.15, .56, 1.62)], .005, 8, 5))
    add("timing_cover", "alu", extrude([(-.12, -.075), (-.155, .02), (-.275, .235), (-.150, .335), (0, .225), (.150, .335), (.275, .235), (.155, .02), (.12, -.075)], .040, lambda a, b, c: A(a, CY + b, 1.757 + c), .008))
    add("timing_cover", "zinc", *(cyl((s * x, CY + y, 1.795), (s * x, CY + y, 1.806), .007, 6) for s in (-1, 1) for x, y in ((.13, 0), (.19, .10), (.25, .21), (.16, .30), (.08, .25))))
    # belt drive
    zb = 1.850
    pul = {"crank_pulley": (0, CY - .005, .078), "water_pump": (.0, CY + .155, .058), "alternator": (.225, CY + .215, .031), "ac_compressor": (.235, CY - .055, .056), "belt_tensioner": (.115, CY + .085, .034), "idler_pulley": (-.120, CY + .205, .034), "power_steering_pump": (-.225, CY + .075, .055)}
    groove = lambda r: [(0, -.016), (r + .003, -.016), (r + .003, -.012)] + [(r - .003 * (i % 2), -.010 + .0033 * i) for i in range(7)] + [(r + .003, .012), (r + .003, .016), (r * .80, .016), (r * .74, .004), (r * .30, .004), (r * .26, .018), (0, .018)]
    for k, (x, y, r) in pul.items():
        add(k, "steel" if k in ("crank_pulley", "water_pump", "power_steering_pump") else "gloss", lathe(groove(r), (x, y, zb), (0, 0, 1), 36))
        add(k, "zinc", cyl((x, y, zb + .012), (x, y, zb + .026), .011, 6))
    x, y, r = pul["alternator"]
    add("alternator", "alu", lathe([(0, 0), (.055, 0), (.070, .012), (.072, .050), (.066, .054), (.066, .062), (.072, .066), (.070, .110), (.052, .125), (0, .125)], (x, y, zb - .03), (0, 0, -1), 32))
    add("alternator", "black", *(rbox((x + .060 * math.cos(a), y + .060 * math.sin(a), zb - .032), (.018, .006, .004), .001, 1, rot("z", math.degrees(a))) for a in np.arange(12) * math.pi / 6))
    add("alternator", "copper", lathe([(.064, .052), (.069, .052), (.069, .064), (.064, .064)], (x, y, zb - .03), (0, 0, -1), 32, True))
    x, y, r = pul["ac_compressor"]
    add("ac_compressor", "alu", lathe([(0, 0), (.050, 0), (.060, .010), (.060, .070), (.064, .072), (.064, .088), (.058, .092), (.052, .160), (0, .165)], (x, y, zb - .028), (0, 0, -1), 28), rbox((x, y + .062, zb - .12), (.05, .03, .05), .008))
    x, y, r = pul["power_steering_pump"]
    add("power_steering_pump", "cast", lathe([(0, 0), (.045, 0), (.050, .01), (.050, .075), (.036, .090), (0, .090)], (x, y, zb - .028), (0, 0, -1), 24))
    add("power_steering_pump", "plastic", rbox((x - .02, y + .115, zb - .06), (.075, .10, .075), .018), cyl((x - .02, y + .165, zb - .06), (x - .02, y + .182, zb - .06), .024, 20))
    x, y, r = pul["water_pump"]
    add("water_pump", "alu", lathe([(0, 0), (.040, 0), (.055, .02), (.062, .05), (0, .05)], (x, y, zb - .020), (0, 0, -1), 28))
    x, y, r = pul["belt_tensioner"]
    add("belt_tensioner", "cast", rbox(((x + .05) / 2 + .04, y - .035, zb - .025), (.040, .095, .020), .008, 2, rot("z", -28)), cyl((x - .012, y - .072, zb - .045), (x - .012, y - .072, zb - .012), .026, 20))
    # the belt runs round the outside of the outer pulleys
    hull = sorted([(x + (r + .003) * math.cos(a), y + (r + .003) * math.sin(a)) for k, (x, y, r) in pul.items() if k not in ("belt_tensioner", "water_pump") for a in np.arange(40) * math.pi / 20])
    ring = _hull(hull)[:-1] + _hull(hull[::-1])[:-1]
    ring = [tuple(A(*a) + (A(*b) - A(*a)) * k) for a, b in zip(ring, ring[1:] + ring[:1]) for k in np.linspace(0, 1, max(2, int(math.dist(a, b) / .03) + 1))[:-1]]
    add("drive_belt", "rubber", _belt(ring, zb))
    # cooling
    add("radiator", "core", rbox((0, .735, 2.150), (.72, .40, .030), .003))
    add("radiator", "alu", *(rbox((0, y, 2.150), (.72, .004, .038), .001, 1) for y in np.linspace(.55, .92, 26)), *(rbox((x, .735, 2.1665), (.003, .395, .004), .001, 1) for x in np.linspace(-.35, .35, 48)))
    add("radiator", "plastic", rbox((0, .950, 2.150), (.76, .050, .060), .014), rbox((0, .520, 2.150), (.76, .050, .060), .014))
    add("radiator_cap", "satin", lathe([(0, 0), (.018, 0), (.018, .012), (.030, .014), (.030, .024), (.012, .028), (0, .028)], (-.16, .972, 2.150), (0, 1, 0), 24))
    add("ac_condenser", "core", rbox((0, .725, 2.215), (.68, .36, .016), .003))
    add("ac_condenser", "alu", *(rbox((0, y, 2.2245), (.68, .006, .006), .001, 1) for y in np.linspace(.555, .895, 18)), cyl((.355, .55, 2.215), (.355, .90, 2.215), .014, 14), cyl((-.355, .55, 2.215), (-.355, .90, 2.215), .014, 14))
    add("fan_shroud", "plastic", _shroud())
    add("cooling_fan", "plastic", lathe([(0, 0), (.050, 0), (.055, .03), (.045, .045), (0, .045)], (0, .735, 2.010), (0, 0, 1), 28), lathe([(.188, 0), (.192, 0), (.192, .035), (.188, .035)], (0, .735, 2.015), (0, 0, 1), 48, True), *_blades(9, (0, .735, 2.030)))
    add("upper_radiator_hose", "rubber", tube([(.24, .950, 2.12), (.24, .965, 2.05), (.20, .960, 1.96), (.09, .905, 1.90), (.05, .870, 1.83)], .021, 14, 7))
    add("lower_radiator_hose", "rubber", tube([(-.26, .520, 2.12), (-.27, .510, 2.05), (-.24, .520, 1.95), (-.12, .600, 1.90), (-.05, .700, 1.84)], .021, 14, 7))
    add("upper_radiator_hose", "zinc", *(lathe([(.0215, -.005), (.0245, -.005), (.0245, .005), (.0215, .005)], c, d, 20, True) for c, d in (((.24, .954, 2.095), (0, -.2, 1)), ((.063, .884, 1.86), (.4, .5, 1)))))
    add("thermostat", "alu", lathe([(0, 0), (.036, 0), (.036, .012), (.026, .018), (.024, .05), (0, .05)], (.045, .860, 1.795), (.05, .15, 1), 24))
    add("coolant_temp_sensor", "green", cyl((-.045, .868, 1.785), (-.045, .905, 1.800), .010, 12), rbox((-.045, .915, 1.803), (.022, .022, .018), .004))
    add("coolant_reservoir", "white", rbox((-.555, .925, 2.10), (.15, .19, .15), .028, 3))
    add("coolant_reservoir", "black", lathe([(0, 0), (.026, 0), (.028, .02), (.024, .026), (0, .026)], (-.555, 1.018, 2.10), (0, 1, 0), 24))
    pair("heater_hoses", "rubber", tube([(.03, .86, 1.24), (.04, .90, 1.16), (.09, .92, 1.08), (.10, .92, 1.00)], .011, 10, 6))
    # air intake
    add("air_filter_box", "plastic", rbox((-.615, .930, 1.76), (.245, .085, .30), .020), rbox((-.615, 1.005, 1.76), (.235, .060, .29), .022), rbox((-.615, .974, 1.76), (.262, .010, .315), .004))
    add("air_filter_box", "steel", *(rbox((-.488, .974, z), (.010, .045, .022), .003) for z in (1.68, 1.84)))
    add("air_filter", "white", rbox((-.615, .974, 1.76), (.215, .022, .270), .004))
    add("maf_sensor", "plastic", cyl((-.505, .995, 1.86), (-.43, .990, 1.895), .037, 24), rbox((-.468, 1.032, 1.88), (.030, .024, .034), .005))
    add("maf_sensor", "gray", rbox((-.468, 1.048, 1.88), (.022, .014, .024), .004))
    add("air_intake_hose", "rubber", tube([(-.43, .990, 1.895), (-.33, .985, 1.930), (-.18, .975, 1.935), (-.05, .960, 1.900), (0, .955, 1.800)], lambda t: .037 + (.0035 * math.sin(t * 95) if .18 < t < .72 else 0), 18, 16))
    # vapor system
    add("purge_valve", "plastic", cyl((.115, .985, 1.300), (.115, .985, 1.375), .019, 20), rbox((.115, 1.008, 1.335), (.026, .022, .030), .005))
    add("purge_valve", "green", rbox((.115, 1.024, 1.335), (.020, .016, .022), .004))
    add("purge_valve", "steel", rbox((.115, .962, 1.337), (.050, .006, .030), .002))
    add("purge_hose", "rubber", tube([(.115, .985, 1.298), (.115, .985, 1.265), (.17, .965, 1.215), (.30, .90, 1.16), (.375, .70, 1.10), (.375, .57, .95)], .0075, 10, 7), tube([(.115, .985, 1.377), (.110, .985, 1.41), (.075, .985, 1.44)], .0075, 10, 5))
    add("pcv_valve", "gray", cyl(bank(-1, .385, 1.33, -.04), bank(-1, .425, 1.33, -.04), .011, 14))
    add("pcv_valve", "rubber", tube([bank(-1, .425, 1.33, -.04), bank(-1, .455, 1.34, -.06), (-.13, 1.0, 1.38), (-.09, .985, 1.40)], .008, 10, 5))
    add("knock_sensor", "gray", cyl((.03, .775, 1.45), (.03, .800, 1.45), .014, 14))
    add("crankshaft_sensor", "plastic", cyl((-.115, .555, 1.735), (-.165, .540, 1.735), .009, 12), rbox((-.172, .538, 1.735), (.020, .022, .024), .004))
    add("starter", "iron", cyl((.215, .565, 1.20), (.215, .565, 1.40), .042, 24), cyl((.255, .620, 1.24), (.255, .620, 1.35), .023, 18))


def _hull(pts):
    out = []
    for q in pts:
        while len(out) > 1 and (out[-1][0] - out[-2][0]) * (q[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0]) <= 0:
            out.pop()
        out.append(q)
    return out


def _belt(ring, z):
    n, c = len(ring), np.mean(ring, axis=0)
    V, F = [], []
    for i, q in enumerate(ring):
        t = unit(A(*ring[(i + 1) % n]) - A(*ring[i - 1]))
        o = A(t[1], -t[0])
        o = o if o @ (A(*q) - c) > 0 else -o
        V += [A(*(A(*q) + o * d), z + w) for d, w in ((0, -.0105), (.005, -.0105), (.005, .0105), (0, .0105))]
    for i in range(n):
        for j in range(4):
            a, b, e, f = i * 4 + j, ((i + 1) % n) * 4 + j, ((i + 1) % n) * 4 + (j + 1) % 4, i * 4 + (j + 1) % 4
            F += [(a, b, e), (a, e, f)]
    return orient(np.array(V), F)


def _shroud():
    """A plate with a round hole: the outline of a rectangle joined to a circle, point by point."""
    n, G = 64, []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        c, s = math.cos(a), math.sin(a)
        k = min(.36 / max(1e-6, abs(c)), .20 / max(1e-6, abs(s)))
        G.append([A(.200 * c, .735 + .200 * min(1, .985) * s, 2.000), A(.203 * c, .735 + .199 * s, 2.070), A(max(-.36, min(.36, c * k)), .735 + max(-.20, min(.20, s * k)), 2.095), A(max(-.36, min(.36, c * k)), .735 + max(-.20, min(.20, s * k)), 2.130)])
    return slab(G, .004)


def _blades(n, c):
    out = []
    for i in range(n):
        R = rot("z", 360 * i / n)
        out.append(slab([[R @ A(r * math.sin(w), r * math.cos(w), .020 - .036 * (w - .10 * r / .19) / .36) + A(*c) for w in np.linspace(-.02 + .5 * (r - .05), .40 + .5 * (r - .05), 6)] for r in np.linspace(.048, .189, 7)], .003))
    return out


# ------------------------------------------------------------------ exhaust, fuel, electrical, brakes under the hood, cabin
def systems():
    ex = lambda pid, pts, r: add(pid, "exhaust", tube(pts, r, 14, 7))
    ex("exhaust_pipe", [(.215, .55, 1.24), (.235, .50, 1.15), (.225, .455, 1.05), (.10, .425, .98), (-.12, .42, .93), (-.235, .425, .80)], .027)
    ex("exhaust_pipe", [(-.215, .55, 1.24), (-.245, .50, 1.14), (-.245, .45, 1.0), (-.235, .425, .80)], .027)
    ex("exhaust_pipe", [(-.235, .425, .80), (-.235, .425, .62)], .031), ex("exhaust_pipe", [(-.235, .425, .28), (-.235, .43, .05), (-.24, .44, -.35), (-.25, .45, -.58)], .031)
    add("catalytic_converter", "exhaust", lathe([(0, 0), (.032, 0), (.034, .02), (.070, .07), (.074, .09), (.074, .26), (.070, .28), (.034, .33), (.032, .35), (0, .35)], (-.235, .425, .625), (0, 0, -1), 28))
    add("catalytic_converter", "satin", rbox((-.235, .356, .45), (.13, .006, .20), .003))
    add("muffler", "satin", rbox((-.255, .455, -.86), (.215, .145, .52), .060, 4))
    add("muffler", "exhaust", cyl((-.25, .45, -.56), (-.25, .45, -.62), .034, 18), cyl((-.255, .47, -1.10), (-.255, .47, -1.17), .034, 18))
    ex("tailpipe", [(-.255, .47, -1.15), (-.265, .54, -1.36), (-.29, .605, -1.62), (-.32, .60, -1.90), (-.44, .52, -2.15), (-.60, .475, -2.36), (-.67, .465, -2.52)], .030)
    add("tailpipe", "chrome", tube([(-.655, .467, -2.49), (-.69, .460, -2.62)], .037, 20, 2))
    for pid, c, d in (("o2_sensor_front_l", (.238, .490, 1.13), (1, .4, 0)), ("o2_sensor_front_r", (-.249, .490, 1.12), (-1, .4, 0)), ("o2_sensor_rear", (-.235, .455, .245), (-.3, 1, 0))):
        c, d = A(*c), unit(A(*d))
        add(pid, "zinc", cyl(c + d * .012, c + d * .035, .0115, 6), cyl(c + d * .035, c + d * .075, .0085, 14))
        add(pid, "gray", tube([c + d * .075, c + d * .11, c + d * .14 + A(0, .05, 0), c + d * .13 + A(0, .10, .03)], .004, 8, 5))
    # fuel and vapor, at the back
    add("fuel_tank", "plastic", rbox((.255, .475, -.72), (.30, .225, .86), .050, 4), rbox((.255, .592, -.72), (.24, .02, .60), .008))
    add("fuel_tank", "steel", _strap(-.48), _strap(-.96))
    add("fuel_pump", "gray", lathe([(0, 0), (.062, 0), (.062, .012), (.045, .016), (.042, .030), (0, .030)], (.255, .600, -.62), (0, 1, 0), 28), cyl((.255, .40, -.62), (.255, .59, -.62), .028, 18))
    add("fuel_filler_neck", "gloss", tube([(.33, .56, -1.12), (.52, .60, -1.16), (.72, .74, -1.18), (.84, .895, -1.185), (.900, .942, -1.185)], .021, 14, 7))
    add("fuel_cap", "black", lathe([(0, 0), (.034, 0), (.036, .006), (.036, .016), (.030, .020), (0, .020)], (.905, .944, -1.185), (1, .25, 0), 24), rbox((.931, .950, -1.185), (.018, .050, .010), .004, 2, rot("z", 14)))
    add("fuel_lines", "steel", *(tube([(.33 + d, .605, -.62), (.395 + d, .58, -.40), (.395 + d, .565, .40), (.375 + d, .60, 1.02), (.33 + d, .80, 1.17), (.21 + d, .90, 1.24), (.105 + d, .895, 1.295)], .005, 8, 6) for d in (0, .016)))
    add("evap_canister", "plastic", rbox((.265, .600, -1.305), (.23, .125, .19), .020, 3), *(rbox((.265 + x, .600, -1.305), (.008, .135, .20), .003) for x in (-.07, 0, .07)))
    add("vent_valve", "plastic", cyl((.105, .625, -1.27), (.145, .625, -1.27), .022, 18), rbox((.100, .650, -1.27), (.028, .022, .026), .005))
    add("vapor_line", "green", tube([(.36, .655, -1.23), (.420, .64, -1.12), (.418, .585, -.40), (.418, .570, .40), (.395, .575, .80), (.375, .57, .95)], .006, 8, 6))
    add("fuel_tank_pressure_sensor", "gray", rbox((.20, .625, -.80), (.030, .028, .038), .006))
    # electrical
    add("battery", "plastic", rbox((.605, .955, 1.78), (.180, .145, .245), .008))
    add("battery", "gray", rbox((.605, 1.035, 1.78), (.182, .022, .247), .007))
    add("battery", "yellow", rbox((.605, 1.048, 1.78), (.10, .003, .10), .001))
    add("battery", "steel", cyl((.65, 1.045, 1.86), (.65, 1.062, 1.86), .009, 14), cyl((.65, 1.045, 1.70), (.65, 1.062, 1.70), .009, 14))
    add("battery_tray", "gloss", rbox((.605, .876, 1.78), (.205, .016, .27), .005), rbox((.605, 1.050, 1.78), (.215, .010, .024), .003))
    add("battery_cables", "red", rbox((.650, 1.064, 1.86), (.034, .020, .046), .008), tube([(.64, 1.066, 1.85), (.55, 1.065, 1.80), (.50, 1.035, 1.66), (.545, 1.02, 1.55)], .0085, 10, 6))
    add("battery_cables", "rubber", rbox((.650, 1.064, 1.70), (.034, .018, .042), .007), tube([(.66, 1.062, 1.70), (.71, 1.05, 1.66), (.735, .98, 1.60), (.73, .92, 1.55)], .0085, 10, 6), tube([(.48, .99, 1.62), (.40, .90, 1.52), (.33, .72, 1.40), (.27, .625, 1.36)], .008, 10, 6))
    add("fuse_box", "black", rbox((.610, .955, 1.450), (.165, .095, .225), .014), rbox((.610, 1.020, 1.450), (.172, .045, .232), .014))
    add("fuse_box", "gray", *(rbox((.610, 1.044, z), (.12, .004, .012), .002) for z in (1.39, 1.42, 1.45, 1.48, 1.51)))
    add("engine_computer", "satin", rbox((-.600, .980, 1.40), (.17, .040, .20), .008), *(rbox((-.600 + d, 1.004, 1.40), (.010, .012, .18), .003) for d in np.linspace(-.07, .07, 7)))
    add("engine_computer", "black", rbox((-.495, .980, 1.40), (.045, .036, .15), .008))
    add("engine_harness", "plastic", tube([(-.47, .98, 1.40), (-.40, .985, 1.32), (-.27, .985, 1.245), (0, .990, 1.225), (.24, .985, 1.24), (.34, .985, 1.33), (.42, .985, 1.45), (.53, .985, 1.46)], .012, 10, 7), tube([(-.27, .985, 1.245), (-.265, 1.0, 1.36), (-.262, .995, 1.68)], .008, 8, 6), tube([(.24, .985, 1.24), (.270, 1.0, 1.36), (.265, .995, 1.68)], .008, 8, 6))
    pair("horn", "gloss", lathe([(0, 0), (.040, 0), (.044, .010), (.044, .028), (.020, .036), (0, .036)], (.30, .62, 2.29), (0, 0, 1), 24))
    add("washer_reservoir", "white", rbox((.590, .905, 2.10), (.165, .190, .130), .026, 3))
    add("washer_reservoir", "blue", lathe([(0, 0), (.030, 0), (.032, .018), (.026, .024), (0, .024)], (.590, .998, 2.10), (0, 1, 0), 22))
    # brakes under the hood
    add("brake_booster", "gloss", lathe([(0, 0), (.060, 0), (.108, .020), (.116, .045), (.116, .060), (.095, .090), (.050, .110), (0, .112)], (.470, .960, 1.005), (0, 0, 1), 36))
    add("brake_master_cylinder", "alu", cyl((.470, .955, 1.115), (.470, .955, 1.265), .021, 18), cyl((.470, .955, 1.115), (.470, .955, 1.125), .040, 20))
    add("brake_master_cylinder", "white", rbox((.470, 1.012, 1.195), (.070, .055, .120), .012))
    add("brake_master_cylinder", "black", lathe([(0, 0), (.026, 0), (.026, .014), (0, .016)], (.470, 1.040, 1.215), (0, 1, 0), 22))
    add("abs_unit", "alu", rbox((.665, .930, 1.19), (.095, .080, .095), .006))
    add("abs_unit", "black", rbox((.665, .930, 1.265), (.105, .092, .050), .008), cyl((.665, .93, 1.14), (.665, .93, 1.075), .030, 20))
    add("brake_lines", "zinc", *(tube([(.62 + .012 * i, .972, 1.17), (.61 + .012 * i, 1.00, 1.16), (.55, .985 - .012 * i, 1.13 + .012 * i), (.500, .955 - .010 * i, 1.16 + .02 * i)], .0033, 6, 6) for i in range(4)), tube([(.66, .90, 1.14), (.60, .75, 1.05), (.52, .60, .95), (.525, .555, .40), (.525, .56, -1.0), (.52, .66, -1.40), (.50, .62, -1.60)], .0035, 6, 7))
    # cabin
    add("firewall", "paint_in", slab([[A(x, y, .985 - .10 * np.clip((.72 - y) / .2, 0, 1)) for x in np.linspace(-.78, .78, 15)] for y in np.linspace(.52, 1.115, 10)], .010))
    floor = lambda x: .535 + .105 * math.exp(-(x / .135) ** 4)
    add("floor", "carpet", slab([[A(x, floor(x), z) for x in np.linspace(-.80, .80, 41)] for z in np.linspace(.89, -1.02, 12)], .016))
    for x, pid in ((.385, "driver_seat"), (-.385, "passenger_seat")):
        add(pid, "cloth", rbox((x, .775, .13), (.50, .125, .50), .050, 4), rbox((x, 1.085, -.205), (.47, .60, .115), .050, 4, rot("x", -13)))
        add(pid, "cloth2", rbox((x, .838, .14), (.28, .030, .42), .014, 3), rbox((x, 1.09, -.146), (.27, .47, .030), .014, 3, rot("x", -13)))
        add(pid, "cloth", *(rbox((x + s * .205, .825, .13), (.075, .055, .44), .025, 3) for s in (-1, 1)), *(rbox((x + s * .195, 1.07, -.150), (.070, .44, .055), .025, 3, rot("x", -13)) for s in (-1, 1)))
        add(pid, "cloth", rbox((x, 1.475, -.315), (.25, .155, .085), .038, 4, rot("x", -8)))
        add(pid, "steel", *(cyl((x + s * .055, 1.36, -.275), (x + s * .055, 1.44, -.300), .006, 10) for s in (-1, 1)), *(rbox((x + s * .18, .640, .10), (.035, .13, .46), .010) for s in (-1, 1)))
    add("rear_seat", "cloth", rbox((0, .765, -.60), (1.42, .14, .44), .050, 4), rbox((0, 1.06, -.875), (1.42, .56, .11), .045, 4, rot("x", -9)), *(rbox((s, 1.415, -.945), (.24, .13, .075), .034, 4) for s in (-.44, .44)))
    add("rear_seat", "cloth2", *(rbox((s, .832, -.59), (.38, .026, .37), .012, 3) for s in (-.44, .44)), *(rbox((s, 1.06, -.818), (.36, .42, .026), .012, 3, rot("x", -9)) for s in (-.44, .44)))
    dp = [(.94, 1.120), (.80, 1.140), (.66, 1.130), (.585, 1.085), (.575, 1.02), (.60, .94), (.655, .86), (.74, .80)]
    add("dashboard", "dash", slab([[A(x, y - .012 * abs(x / .78) ** 3, z + .03 * abs(x / .78) ** 3) for x in np.linspace(-.78, .78, 31)] for z, y in spline(dp, 5)], .02))
    add("dashboard", "gloss", rbox((0, 1.02, .578), (.27, .165, .020), .010), rbox((.385, 1.085, .600), (.33, .100, .030), .014), rbox((-.40, .93, .592), (.36, .10, .012), .006), *(rbox((x, 1.055, .578), (.10, .050, .014), .006) for x in (-.62, -.22, .20, .64)))
    add("dashboard", "screen", rbox((0, 1.035, .5665), (.235, .118, .006), .002), rbox((.385, 1.085, .5835), (.28, .068, .005), .002))
    add("dashboard", "satin", *(lathe([(0, 0), (.016, 0), (.018, .012), (0, .014)], (x, .945, .570), (0, 0, -1), 20) for x in (-.09, -.03, .03, .09)))
    tilt = unit(A(0, .42, -.9))
    u, v = A(1, 0, 0), np.cross(tilt, A(1, 0, 0))
    c = A(.385, 1.065, .400)
    add("steering_wheel", "black", tube([c + (u * math.cos(a) + v * math.sin(a)) * .185 for a in np.arange(40) * math.pi / 20], .0155, 12, 1, True), lathe([(0, -.03), (.055, -.03), (.072, 0), (.060, .018), (0, .024)], c - tilt * .010, tilt, 28))
    add("steering_wheel", "satin", *(tube([c + (u * math.cos(a) + v * math.sin(a)) * .055, c + (u * math.cos(a) + v * math.sin(a)) * .178], .011, 10, 2) for a in (0, math.pi, -math.pi / 2)))
    add("steering_wheel", "dash", cyl(c - tilt * .03, c - tilt * .24, .036, 20))
    add("center_console", "dash", rbox((0, .755, .10), (.215, .20, .70), .030, 3), rbox((0, .880, -.13), (.205, .065, .26), .024, 3))
    add("center_console", "gloss", rbox((0, .858, .26), (.16, .010, .26), .004), *(lathe([(.034, 0), (.040, 0), (.040, .008), (.034, .008)], (0, .862, z), (0, 1, 0), 24, True) for z in (.09, .175)))
    add("shifter", "black", cyl((.0, .86, .33), (0, .965, .315), .012, 12), rbox((0, .985, .312), (.050, .070, .055), .020, 3))
    add("brake_pedal", "steel", tube([(.33, .93, .92), (.33, .80, .86), (.33, .70, .80)], .010, 10, 4))
    add("brake_pedal", "rubber", rbox((.33, .695, .790), (.095, .055, .018), .007, 2, rot("x", 30)))
    add("gas_pedal", "rubber", rbox((.215, .665, .800), (.052, .150, .018), .007, 2, rot("x", 28)))
    add("obd_port", "white", extrude([(-.024, -.009), (.024, -.009), (.021, .009), (-.021, .009)], .026, lambda a, b, q: A(.30 + a, .820 + b, .640 + q), .002))
    add("obd_port", "black", extrude([(-.019, -.005), (.019, -.005), (.017, .005), (-.017, .005)], .004, lambda a, b, q: A(.30 + a, .820 + b, .6365 + q)))
    add("obd_port", "zinc", *(rbox((.30 + (i - 3.5) * .0044, .820 + s * .0028, .6355), (.0018, .0018, .003), .0004, 1) for i in range(8) for s in (-1, 1)))
    add("cabin_fuse_box", "black", rbox((.655, .845, .72), (.13, .15, .06), .010))
    add("cabin_fuse_box", "blue", *(rbox((.655 + x, .845 + y, .686), (.018, .010, .010), .002) for x in (-.036, -.012, .012, .036) for y in (-.045, .015)))
    add("cabin_fuse_box", "red", *(rbox((.655 + x, .845 + y, .686), (.018, .010, .010), .002) for x in (-.036, -.012, .012, .036) for y in (-.015, .045)))
    add("cabin_air_filter", "white", rbox((-.44, .885, .76), (.22, .022, .20), .004), *(rbox((-.44, .898, z), (.21, .006, .006), .001, 1) for z in np.linspace(.67, .85, 12)))
    add("blower_motor", "plastic", lathe([(0, 0), (.070, 0), (.078, .02), (.078, .08), (.060, .10), (0, .10)], (-.44, .735, .76), (0, 1, 0), 28))
    add("rearview_mirror", "gloss", rbox((0, 1.575, .315), (.235, .062, .026), .012, 3), cyl((0, 1.60, .325), (0, 1.660, .355), .008, 10))


def _strap(z):
    pts = [A(x, y, z) for x, y in ((.098, .600), (.098, .420), (.118, .372), (.160, .3585), (.255, .357), (.350, .3585), (.392, .372), (.412, .420), (.412, .600))]
    V = [[p + A(0, 0, d) for d in (-.018, 0, .018)] for p in pts]
    return slab(V, .004)


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "vehicles" / "demo-pickup" / "demo_pickup.glb"
    body(), chassis(), engine(), systems()
    tris, size = write_glb(out, P, MATS, dict(about="A made-up pickup. Units: meters. +X driver's side, +Y up, +Z front, ground at 0."), "demo_pickup")
    print(f"{out.name}: {len(P)} parts, {tris:,} triangles, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
