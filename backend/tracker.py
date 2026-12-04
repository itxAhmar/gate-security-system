# Copyright (c) 2026 Muhammad Ahmar. See LICENSE.
"""
tracker.py
A small, dependency-free centroid tracker: matches this frame's detections to
last frame's tracked objects by nearest centroid, and reports when a track
crosses the virtual gate line (used to decide ENTRY vs EXIT).

This is intentionally simple (no Kalman filter, no re-identification). It
works well for a single-lane gate with a handful of vehicles moving through
at a time, which matches the SRD's use case. If a class project needs to
handle heavy multi-lane traffic later, this is the file to upgrade first.
"""
import math

MAX_DISTANCE = 150      # pixels — how far a centroid can move between checks and still be "the same" vehicle.
                        # Kept generous on purpose: on CPU-only hardware, two consecutive AI checks on the
                        # same vehicle can be a noticeable fraction of a second apart, and a too-tight distance
                        # here fragments one real crossing into several short-lived tracks that never individually
                        # get seen on both sides of the line. A single-lane gate rarely has two distinct vehicles
                        # this close together, so the risk of merging two different vehicles stays low.
MAX_MISSED = 12          # frames a track can go undetected before it's dropped


class Track:
    __slots__ = ("id", "cx", "cy", "prev_cy", "box", "cls", "conf", "missed", "crossed", "plate_locked", "first_side")

    def __init__(self, tid, cx, cy, box, cls, conf):
        self.id = tid
        self.cx, self.cy = cx, cy
        self.prev_cy = cy
        self.box = box
        self.cls = cls
        self.conf = conf
        self.missed = 0
        self.crossed = False     # so we only fire one crossing event per track
        self.plate_locked = None  # plate text once OCR succeeds, so we don't re-run OCR every frame
        self.first_side = None   # 'above' or 'below' the line, set the first time this track is checked


class CentroidTracker:
    def __init__(self):
        self._tracks: dict[int, Track] = {}
        self._next_id = 1

    @property
    def tracks(self):
        return self._tracks

    def update(self, detections):
        """detections: list of (box(x1,y1,x2,y2), cls, conf). Returns the live track list."""
        centroids = [((d[0][0] + d[0][2]) / 2, (d[0][1] + d[0][3]) / 2) for d in detections]
        used_tracks, used_dets = set(), set()

        # Greedy nearest-neighbour match — fine at this object count (a handful of vehicles).
        pairs = []
        for ti, t in self._tracks.items():
            for di, (cx, cy) in enumerate(centroids):
                dist = math.hypot(t.cx - cx, t.cy - cy)
                if dist <= MAX_DISTANCE:
                    pairs.append((dist, ti, di))
        pairs.sort(key=lambda p: p[0])
        for dist, ti, di in pairs:
            if ti in used_tracks or di in used_dets:
                continue
            used_tracks.add(ti); used_dets.add(di)
            t = self._tracks[ti]
            box, cls, conf = detections[di]
            t.prev_cy = t.cy
            t.cx, t.cy = centroids[di]
            t.box, t.cls, t.conf = box, cls, conf
            t.missed = 0

        for di, (box, cls, conf) in enumerate(detections):
            if di in used_dets:
                continue
            cx, cy = centroids[di]
            self._tracks[self._next_id] = Track(self._next_id, cx, cy, box, cls, conf)
            self._next_id += 1

        for ti in list(self._tracks):
            if ti not in used_tracks:
                t = self._tracks[ti]
                t.missed += 1
                if t.missed > MAX_MISSED:
                    del self._tracks[ti]

        return list(self._tracks.values())

    def check_crossing(self, track: Track, line_y: float, entry_direction: str):
        """Returns 'ENTRY', 'EXIT', or None. Fires once per track (crossed flag).

        Compares the side this track was FIRST ever seen on against its
        CURRENT side, not "previous call vs this call". On a CPU-only
        machine, AI inference is slow enough that two consecutive checks on
        the same track can be a second or more apart — long enough for a
        vehicle to cross the line entirely between them, so "previous call's
        position" is often already on the far side too, and a strict
        previous-vs-current straddle silently never fires. Comparing against
        the first-ever-observed side still catches the crossing even when
        every single sample in between was missed."""
        if track.crossed:
            return None
        side = "above" if track.cy < line_y else "below"
        if track.first_side is None:
            track.first_side = side
            return None  # just establishing where this track started out
        if side == track.first_side:
            return None  # still on the side it started on
        track.crossed = True
        moved_down = track.first_side == "above" and side == "below"
        if entry_direction == "down":
            return "ENTRY" if moved_down else "EXIT"
        return "EXIT" if moved_down else "ENTRY"
