# Writes tests/wild-10min.txt: 8 synthetic tracks of wild play, 37,500 frames together (MAX_TOTAL_SAMPLES), to measure
# what a full 10-minute export costs in elements at the worst realistic data rate:
#   python tools/gen_wild_export.py [--seed N] [--worst]
# fast aim with flicks and mouse noise, ADAD strafing, jumps, dashes, blinks, flight, deaths and respawns, held fire,
# ability presses, and health changing often (damage, heals over time). decoded back and checked like gen_test_exports

import argparse
import io
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_import as G

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, "..", "tests")
DT = 0.016
FRAMES = 37500
TRACKS = 8
GROUND, DEAD = 8192, 16384
PRIMARY, SECONDARY, AB1, AB2, ULT, JUMP, CROUCH, MELEE, RELOAD = 1, 2, 4, 8, 16, 64, 128, 256, 512
IN_USE1, IN_USE2 = 1024, 2048

# (name, AllHeroes index, run speed, jump speed, movement ability)
HEROES = [("Tracer", 0, 6.0, 5.5, "blink"), ("Genji", 1, 5.5, 5.5, "dash"), ("Pharah", 2, 5.5, 5.5, "fly"),
          ("Lucio", 3, 6.5, 5.5, "speed"), ("Soldier", 17, 5.5, 5.5, "sprint"), ("Doomfist", 4, 5.5, 5.5, "leap"),
          ("Mercy", 5, 5.5, 5.5, "glide"), ("Ana", 6, 5.5, 5.5, "none")]


def q_hp(hp):
    return round(hp * 1024) / 1024


def wild_track(k, n, rnd):
    name, hero, run, jump_v, ability = HEROES[k % len(HEROES)]
    T = G.Track(k, hero, k % 2, 0, n, [])
    max_hp = 200.0
    px, py, pz = rnd.uniform(-20, 20), 0.0, rnd.uniform(-20, 20)
    vx = vy = vz = 0.0
    yaw, pitch = rnd.uniform(-180, 180), 0.0
    counts_yaw = counts_pitch = 0                       # mouse counts, so aim moves in sensitivity steps
    mstep = 0.0066 * rnd.uniform(3, 8)                  # degrees per count
    yaw_rate = pitch_rate = 0.0                         # tracking speed, degrees per frame
    flick = []                                          # remaining per-frame flick moves (yaw, pitch)
    tx = tz = 0.0
    next_throttle = 0
    hp = max_hp
    dead_until = -1
    next_death = rnd.randint(2500, 4500)
    heal_until = -1
    last_hit = -1000
    fire_until = -1
    next_fire = 0
    in_use_until = -1
    next_ability = rnd.randint(60, 200)
    dash_until = -1
    dash_v = (0.0, 0.0)
    press = {}                                          # button bit -> frame its tap ends
    flying = False

    for s in range(n):
        b = 0
        # death and respawn: the corpse stays put, then a respawn teleports back
        if s == next_death:
            dead_until = s + 625
            hp = 0.0
        if s < dead_until:
            b |= DEAD
            if py <= 0.0:
                b |= GROUND
            vy = vy - 17.5 * DT if py > 0 else 0.0
            py = max(0.0, py + vy * DT)
            T.x[s], T.y[s], T.z[s], T.yaw[s], T.pitch[s] = px, py, pz, G.wrap(yaw), pitch
            T.b[s], T.hp[s], T.tx[s], T.tz[s] = b, q_hp(hp), 0.0, 0.0
            continue
        if s == dead_until:
            px, py, pz = rnd.uniform(-30, 30), 0.0, rnd.uniform(-30, 30)
            vx = vy = vz = 0.0
            hp = max_hp
            next_death = s + rnd.randint(2500, 4500)

        # aim: tracking that changes speed, flicks, mouse noise
        if not flick and rnd.random() < 0.012:
            dy, dp = rnd.uniform(-160, 160), rnd.uniform(-35, 35)
            f = rnd.randint(4, 10)
            w = [math.sin(math.pi * (i + 0.5) / f) for i in range(f)]
            tw = sum(w)
            flick = [(dy * x / tw, dp * x / tw) for x in w]
        if rnd.random() < 0.04:
            yaw_rate = rnd.gauss(0, 2.5)
            pitch_rate = rnd.gauss(0, 0.4)
        my, mp = yaw_rate + rnd.gauss(0, 0.35), pitch_rate + rnd.gauss(0, 0.12)
        if flick:
            fy, fp = flick.pop(0)
            my += fy; mp += fp
        counts_yaw += round(my / mstep)
        counts_pitch += round(mp / mstep)
        yaw = counts_yaw * mstep
        pitch = max(-89.0, min(89.0, counts_pitch * mstep))
        counts_pitch = round(pitch / mstep)

        # throttle: keyboard, strafing changes several times a second
        if s >= next_throttle:
            tx = rnd.choice((-1.0, 0.0, 1.0, 1.0, -1.0))
            tz = rnd.choice((1.0, 1.0, 0.0, -1.0))
            next_throttle = s + rnd.randint(6, 40)
        on_ground = py <= 0.0 and vy <= 0.0
        ry = math.radians(yaw)
        fx, fz = math.sin(ry), math.cos(ry)             # forward
        lx, lz = fz, -fx                                # left
        mag = math.hypot(tx, tz) or 1.0
        speed = run * (1.45 if ability in ("sprint", "speed") and tz > 0 else 1.0)
        wx = (fx * tz + lx * tx) / mag * speed
        wz = (fz * tz + lz * tx) / mag * speed

        # movement abilities
        if s >= next_ability:
            next_ability = s + rnd.randint(120, 400)
            press[AB1 if rnd.random() < 0.6 else AB2] = s + rnd.randint(2, 6)
            in_use_until = s + rnd.randint(15, 80)
            if ability == "blink":
                d = 7.5
                px += fx * d * (1 if tz >= 0 else -1) + lx * d * tx * 0.5
                pz += fz * d * (1 if tz >= 0 else -1) + lz * d * tx * 0.5
            elif ability == "dash":
                dash_until = s + 15
                dash_v = (fx * 50, fz * 50)
            elif ability == "leap":
                vy = 9.0
                dash_until = s + 40
                dash_v = (fx * 15, fz * 15)
            elif ability == "fly":
                vy = 16.0
                flying = True
            elif ability == "glide":
                dash_until = s + 30
                dash_v = (fx * 17, fz * 17)
                vy = max(vy, 3.0)
        if s < dash_until:
            vx, vz = dash_v
        else:
            a = 0.35 if on_ground else 0.04
            vx += (wx - vx) * a
            vz += (wz - vz) * a

        # jumps, gravity, hover
        if on_ground and rnd.random() < 0.025:
            vy = jump_v
            press[JUMP] = s + rnd.randint(2, 8)
        if not (py <= 0.0 and vy <= 0.0):
            g = 17.5
            if ability == "fly" and flying and rnd.random() < 0.9:
                g = 3.0                                 # hovering
                press[JUMP] = s + 2
            vy -= g * DT
        py += vy * DT
        if py <= 0.0:
            py, vy = 0.0, 0.0
            flying = flying and rnd.random() < 0.98
        if rnd.random() < 0.004:                        # knockback
            vx += rnd.uniform(-10, 10); vz += rnd.uniform(-10, 10); vy = max(vy, rnd.uniform(2, 7))
        px += vx * DT; pz += vz * DT
        px = max(-60.0, min(60.0, px)); pz = max(-60.0, min(60.0, pz))

        # buttons: held fire in bursts, secondary, taps
        if s >= next_fire:
            fire_until = s + rnd.randint(15, 140)
            next_fire = fire_until + rnd.randint(5, 90)
        if s < fire_until:
            b |= PRIMARY
        if rnd.random() < 0.006:
            press[SECONDARY] = s + rnd.randint(3, 50)
        for bit, p in ((CROUCH, 0.01), (MELEE, 0.004), (RELOAD, 0.002), (ULT, 0.0003)):
            if rnd.random() < p:
                press[bit] = s + rnd.randint(2, 12)
        for bit, end in press.items():
            if s < end:
                b |= bit
        if s < in_use_until:
            b |= IN_USE1
        if py <= 0.0:
            b |= GROUND

        # health: hits, heals over time, regen, max_hp cap
        if rnd.random() < 0.005:
            hp -= rnd.choice((6, 9, 12, 19, 20, 25, 30, 40, 70, 120)) * rnd.uniform(0.9, 1.1)
            last_hit = s
            if hp <= 0:
                next_death = s + 1
        if s >= heal_until and rnd.random() < 0.002:
            heal_until = s + rnd.randint(60, 300)
        if s < heal_until:
            hp += 55 * DT * (0.7 if s - last_hit < 188 else 1.0)
        elif s - last_hit > 375:
            hp += (10 + 0.05 * max_hp) * DT
        hp = min(max_hp, max(1.0, hp))

        T.x[s], T.y[s], T.z[s] = px, py, pz
        T.yaw[s], T.pitch[s] = G.wrap(yaw), pitch
        T.b[s], T.hp[s], T.tx[s], T.tz[s] = b, q_hp(hp), tx, tz
    return T


# --worst: every frame forces the widest key on every channel, 19 chars a frame. height jumps over 2000 steps (0.49 m) and
# yaw over 20 degrees make absolute position and facing keys, and health changing makes a full steps key
def worst_track(k, n, rnd):
    T = G.Track(k, HEROES[k % len(HEROES)][1], k % 2, 0, n, [])
    bits = (PRIMARY, SECONDARY, AB1, AB2, ULT, JUMP, CROUCH, MELEE, RELOAD, IN_USE1, IN_USE2)
    py, yaw = 0.0, 0.0
    for s in range(n):
        py = (py + rnd.uniform(1, 29)) % 30
        yaw += rnd.uniform(21, 339)
        T.x[s], T.y[s], T.z[s] = rnd.uniform(-60, 60), py, rnd.uniform(-60, 60)
        T.yaw[s], T.pitch[s] = G.wrap(yaw), rnd.uniform(-89, 89)
        T.b[s] = sum(bit for bit in bits if rnd.random() < 0.5)
        T.hp[s] = q_hp(rnd.uniform(1, 200))
        T.tx[s], T.tz[s] = rnd.uniform(-1, 1), rnd.uniform(-1, 1)
    return T


class Measured(G.Encoder):
    # chars per channel: position, facing, steps
    def __init__(self, *a):
        super().__init__(*a)
        self.per = [0, 0, 0]

    def curve(self, T, c):
        n0 = len(self.chars)
        super().curve(T, c)
        self.per[c] += len(self.chars) - n0

    def steps(self, T):
        n0 = len(self.chars)
        super().steps(T)
        self.per[2] += len(self.chars) - n0


def main():
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--worst", action="store_true", help="movement impossible in play, the most chars a frame can cost")
    ap.add_argument("--out")
    args = ap.parse_args()
    args.out = args.out or os.path.join(TESTS, "wild-worst-10min.txt" if args.worst else "wild-10min.txt")
    rnd = random.Random(args.seed)
    per = FRAMES // TRACKS
    gen = worst_track if args.worst else wild_track
    src = [gen(k,per + (1 if k < FRAMES % TRACKS else 0), rnd) for k in range(TRACKS)]
    total = sum(T.n for T in src)
    enc = Measured(0.0057, 0.01)
    data = enc.encode(src, 0, len(src), 0, max(T.n for T in src))
    text, _ = G.rules_text(data, src, len(src), 6001 + args.seed, "Workshop Chamber")
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    _, chars, gap, trees, rules, worst_p, worst_a, step_err, _, _ = G.check(args.out, src, "")

    data_chars = chars - gap
    # in game: a tree is 53 elements (measured), a rule about 20 more (its condition, If block and the array set)
    elements = trees * 53 + rules * 20
    print(f"{os.path.basename(args.out)}: {len(src)} tracks, {total} frames, {data_chars:,} data chars, "
          f"{data_chars / total:.2f} chars/frame, {trees} trees, {rules} rules")
    print(f"  channels per frame: position {enc.per[0] / total:.2f}, facing {enc.per[1] / total:.2f}, steps {enc.per[2] / total:.2f}")
    print(f"  decoded back: worst position {worst_p * 100:.2f} cm, worst facing {worst_a:.3f} deg, steps frames wrong: {step_err}")
    print(f"  estimated paste: ~{elements:,} elements ({trees} x 53 + {rules} x 20)")
    for T in src:
        hp_changes = sum(T.hp[s] != T.hp[s - 1] for s in range(1, T.n))
        dead = sum(1 for s in range(T.n) if T.b[s] & DEAD)
        print(f"  track {T.t} {HEROES[T.t % len(HEROES)][0]:8} health changes {hp_changes / T.n * 62.5:4.1f}/s, dead {dead / T.n:4.0%}")


if __name__ == "__main__":
    main()
