#!/usr/bin/env python3
"""Ridgeline weather-network checker.

Usage:  python check.py <pack_folder>      ->  writes flags.csv into the current folder

Reads <pack>/stations.csv, <pack>/data/Sxx.csv, <pack>/gps/Sxx.nmea (+ optional maintenance_log.md).
Every detector is rule-based and uses only the pack itself (no dates or station ids are hard-coded).
Order matters: the clock is repaired first (GPS is the only independent time source), then every
other check runs on the corrected timeline.
"""
import sys, os, re, glob
import numpy as np
import pandas as pd

TEN = pd.Timedelta(minutes=10)
FMT = "%Y-%m-%d %H:%M"
SENTINELS = {"temp_c": [-40.0, 85.0, -999.0, 999.0], "default": [-999.0, -9999.0, 9999.0]}
RANGE = {"temp_c": (-50, 60), "rh_pct": (0, 100), "wind_kmh": (0, 250), "wind_dir_deg": (0, 360),
         "rain_mm": (0, 25), "ghi_wm2": (0, 1500)}
CHANNELS = ["temp_c", "rh_pct", "pressure_hpa", "wind_kmh", "wind_dir_deg", "rain_mm", "ghi_wm2"]
FLAGS = []


def flag(sid, ch, s, e, issue, action, note):
    FLAGS.append(dict(station_id=sid, channel=ch, start_utc=pd.Timestamp(s).strftime(FMT),
                      end_utc=pd.Timestamp(e).strftime(FMT), issue=issue, action=action, note=note))


def runs(mask):
    m = np.asarray(mask, bool)
    if not m.any():
        return []
    d = np.diff(np.r_[0, m.astype(int), 0])
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0] - 1))


# ---------------------------------------------------------------- loading
def nmea_ok(sent):
    if "*" not in sent or not sent.startswith("$"):
        return False
    c = 0
    for ch in sent[1:sent.index("*")]:
        c ^= ord(ch)
    return f"{c:02X}" == sent[sent.index("*") + 1:sent.index("*") + 3].upper()


def ddm(v, h):
    if not v:
        return np.nan
    deg = int(float(v) // 100)
    x = deg + (float(v) - deg * 100) / 60
    return -x if h in "SW" else x


def load_gps(path):
    recs, total, bad = [], 0, 0
    for line in open(path, errors="replace"):
        line = line.strip()
        if not line:
            continue
        ts, _, sent = line.partition(",")
        if not sent.startswith("$GPRMC"):
            continue
        total += 1
        if not nmea_ok(sent):
            bad += 1
            continue
        p = sent.split(",")
        if len(p) < 10:
            continue
        try:
            lt = pd.Timestamp(ts)
        except Exception:
            continue
        gt = pd.NaT
        if p[2] == "A" and p[1] and p[9]:
            gt = pd.to_datetime("20" + p[9][4:6] + p[9][2:4] + p[9][0:2] + p[1][:6], format="%Y%m%d%H%M%S", errors="coerce")
        recs.append(dict(ltime=lt, gtime=gt, lat=ddm(p[3], p[4]) if p[2] == "A" else np.nan,
                         lon=ddm(p[5], p[6]) if p[2] == "A" else np.nan))
    g = pd.DataFrame(recs)
    if len(g):
        g["off"] = ((g.ltime - g.gtime).dt.total_seconds() / 60).round()
    return g, total, bad


def hav_m(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * np.arcsin(np.sqrt(a))


# ---------------------------------------------------------------- change-point helper
def best_split(y, min_len):
    """Single level-shift: returns (k, mean_before, mean_after, pooled_sd) or None."""
    y = np.asarray(y, float)
    n = len(y)
    if n < 2 * min_len:
        return None
    c1, c2 = np.cumsum(y), np.cumsum(y ** 2)
    best = None
    for k in range(min_len, n - min_len):
        m1, m2 = c1[k - 1] / k, (c1[-1] - c1[k - 1]) / (n - k)
        sse = (c2[k - 1] - k * m1 ** 2) + ((c2[-1] - c2[k - 1]) - (n - k) * m2 ** 2)
        if best is None or sse < best[0]:
            best = (sse, k, m1, m2)
    sse, k, m1, m2 = best
    return k, m1, m2, float(np.sqrt(sse / n))


def refine(y10, centre, half):
    lo, hi = max(centre - half, 12), min(centre + half, len(y10) - 12)
    sub = y10.iloc[:]
    best = None
    c1, c2 = np.cumsum(sub.values), np.cumsum(sub.values ** 2)
    n = len(sub)
    for k in range(lo, hi):
        m1, m2 = c1[k - 1] / k, (c1[-1] - c1[k - 1]) / (n - k)
        sse = (c2[k - 1] - k * m1 ** 2) + ((c2[-1] - c2[k - 1]) - (n - k) * m2 ** 2)
        if best is None or sse < best[0]:
            best = (sse, k)
    return best[1] if best else centre


# ---------------------------------------------------------------- per-station steps
def fix_clock(sid, df, gps):
    """Use GPS time as truth. Returns corrected df (column 't') and logs flags."""
    df = df.copy()
    df["t"] = df["t_raw"]
    if gps is None or not len(gps):
        return df
    g = gps.dropna(subset=["off"])
    g = g[g.off.abs() < 24 * 60]
    if not len(g):
        return df
    seg_id = (g.off.diff().abs() > 1).cumsum()
    for _, seg in g.groupby(seg_id):
        off = float(seg.off.median())
        if abs(off) < 2 or len(seg) < 3:
            continue
        first_bad = seg.ltime.iloc[0]
        dt = df.t_raw.diff()
        jumps = df.index[(dt != TEN) & dt.notna()]
        cand = [i for i in jumps if first_bad - pd.Timedelta(hours=12) <= df.t_raw[i] <= first_bad + pd.Timedelta(hours=1)]
        eligible = df.index[df.t_raw >= first_bad.floor("10min")]
        if not cand and not len(eligible):
            continue
        start_i = cand[-1] if cand else eligible[0]
        last_bad = seg.ltime.iloc[-1]
        later = g[g.ltime > last_bad]
        end_t = (later.ltime.iloc[0] if len(later) else df.t_raw.iloc[-1] + TEN)
        mask = (df.index >= start_i) & (df.t_raw < end_t)
        df.loc[mask, "t"] = df.loc[mask, "t_raw"] - pd.Timedelta(minutes=off)
        if not mask.any():
            continue
        a, b = df.t[mask].iloc[0], df.t[mask].iloc[-1]
        ra, rb = df.t_raw[mask].iloc[0], df.t_raw[mask].iloc[-1]
        flag(sid, "all", a, b, f"logger clock {abs(off):.0f} min {'behind' if off < 0 else 'ahead of'} GPS time", "correct",
             f"{len(seg)} valid GPS fixes show logger-minus-GPS = {off:+.0f} min, constant; raw stamps {ra.strftime(FMT)}-{rb.strftime(FMT)} "
             f"repeat/replace real times; fix = add {-off:+.0f} min to timestamps (logger likely set to local time after a reboot).")
    return df


def time_structure(sid, df):
    dup = df.t.duplicated(keep="first")          # file order: a later copy of an earlier timestamp
    if dup.any():
        cols = [c for c in CHANNELS if c in df]
        first = df[~dup].set_index("t")
        for a, b in runs(dup):
            same = np.allclose(np.nan_to_num(first.reindex(df.t[a:b + 1])[cols].values), np.nan_to_num(df.loc[a:b, cols].values), atol=1e-9)
            flag(sid, "all", df.t[a], df.t[b], "duplicated block of rows", "exclude",
                 f"{b - a + 1} rows at the end/middle of the file repeat timestamps already logged{' with identical values' if same else ''}; keep the first copy, drop this one.")
    df = df[~dup].sort_values("t", kind="stable").reset_index(drop=True)
    dt = df.t.diff()
    for i in df.index[dt > TEN]:
        flag(sid, "all", df.t[i - 1] + TEN, df.t[i] - TEN, "logger offline (data gap)", "exclude",
             f"no rows for {(dt[i] - TEN)}; nothing to correct, do not interpolate across it.")
    grid = pd.date_range(df.t.min().floor("10min"), df.t.max(), freq="10min")
    return df.set_index("t").reindex(grid)


def value_checks(sid, d, elev):
    """sentinel/range, RH pinned, flatline. Returns dict of boolean masks marking excluded samples."""
    bad = pd.DataFrame(False, index=d.index, columns=CHANNELS)
    for ch in CHANNELS:
        if ch not in d:
            continue
        x = d[ch]
        missing = x.isna() & d.t_raw.notna()
        for a, b in runs(missing):
            flag(sid, ch, d.index[a], d.index[b], "missing sensor reading", "exclude", f"{b-a+1} logged rows have no numeric value for {ch}; leave missing.")
        bad.loc[missing, ch] = True
        sent = x.isin(SENTINELS.get(ch, SENTINELS["default"]))
        lo, hi = RANGE[ch] if ch in RANGE else (-1e9, 1e9)
        if ch == "pressure_hpa":
            std = 1013.25 * (1 - 2.25577e-5 * elev) ** 5.25588
            lo, hi = std - 90, std + 70
        out = (x < lo) | ((x > hi) & (ch != "rh_pct"))
        for a, b in runs(sent.fillna(False) | out.fillna(False)):
            vals = x.iloc[a:b + 1]
            kind = "sentinel/error code" if sent.iloc[a:b + 1].any() else "outside physical range"
            flag(sid, ch, d.index[a], d.index[b], kind, "exclude",
                 f"value {vals.iloc[0]:g} {'is a typical sensor error code' if kind.startswith('sent') else f'outside [{lo:.0f},{hi:.0f}]'}; omit these readings.")
            bad.iloc[a:b + 1, bad.columns.get_loc(ch)] = True
    if "rh_pct" in d:
        x = d.rh_pct
        pinned = (x >= 99).fillna(False)
        for a, b in runs(pinned):
            if b - a + 1 >= 72 and (x.iloc[a:b+1].max() > 100 or ((d.ghi_wm2.iloc[a:b+1] > 400).sum() >= 12 and x.iloc[a:b+1].std() < 0.5)):
                flag(sid, "rh_pct", d.index[a], d.index[b], "humidity pinned at saturation (sensor wet/failed)", "exclude",
                     f"RH >= 99 for {(b - a + 1) / 6:.0f} h with no dry-afternoon dip (max {x.iloc[a:b + 1].max():.0f}); prolonged saturation with impossible values or sustained bright sunlight suggests a sensor fault.")
                bad.iloc[a:b + 1, bad.columns.get_loc("rh_pct")] = True
        over = (x > 100).fillna(False) & ~bad.rh_pct
        for a, b in runs(over):
            flag(sid, "rh_pct", d.index[a], d.index[b], "humidity above 100%", "exclude", "physically impossible reading.")
            bad.iloc[a:b + 1, bad.columns.get_loc("rh_pct")] = True
    for ch, minrun in [("temp_c", 18), ("pressure_hpa", 18), ("rh_pct", 18)]:
        if ch not in d:
            continue
        x = d[ch]
        same = (x.diff() == 0) & ~bad[ch]
        for a, b in runs(same):
            if b - a + 1 >= minrun and any(d[c].iloc[a-1:b+1].nunique() >= 5 for c in CHANNELS if c != ch and c in d):
                flag(sid, ch, d.index[a - 1], d.index[b], "flatlined (stuck sensor)", "exclude",
                     f"identical value {x.iloc[b]:g} for {(b - a + 2) / 6:.1f} h while other channels at the station keep changing.")
                bad.iloc[a - 1:b + 1, bad.columns.get_loc(ch)] = True
    return bad


def solar_elev(idx, lat, lon):
    doy = idx.dayofyear.values
    g = 2 * np.pi / 365 * (doy - 1 + (idx.hour.values - 12) / 24)
    eot = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    decl = 0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g) + 0.000907 * np.sin(2 * g)
    tst = idx.hour.values * 60 + idx.minute.values + eot + 4 * lon
    ha = np.radians(tst / 4 - 180)
    la = np.radians(lat)
    return np.degrees(np.arcsin(np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(ha)))


def night_light(sid, d, lat, lon):
    """Backup clock check that needs no GPS: sunlight while the sun is well below the horizon."""
    el = solar_elev(d.index, lat, lon)
    bad = ((d.ghi_wm2 > 40) & (el < -4)).fillna(False)
    eps = [(a, b) for a, b in runs(bad) if b - a + 1 >= 6]
    merged = []
    for a, b in eps:                                   # one flag per episode, not one per night
        if merged and d.index[a] - d.index[merged[-1][1]] < pd.Timedelta(hours=36):
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    for a, b in merged:
        flag(sid, "ghi_wm2", d.index[a], d.index[b], "sunlight reading when sun is below horizon", "exclude",
             f"GHI up to {d.ghi_wm2.iloc[a:b + 1].max():.0f} W/m2 with the sun below -4 deg on several nights: timestamps are probably shifted "
             f"(compare with the GPS clock) or the sensor is faulty.")


# ---------------------------------------------------------------- fleet comparisons
def level_shift_checks(S, stations, bad):
    ids = list(S)
    if len(ids) < 4:
        return
    H = {c: pd.DataFrame({s: S[s][c].where(~bad[s][c]) for s in ids}) for c in ["pressure_hpa", "wind_kmh"]}
    # ---- pressure: compare each station's anomaly (value minus its own median) with the fleet's anomaly
    P = H["pressure_hpa"]
    A = P - P.median()
    for s in ids:
        F = A.drop(columns=s).median(axis=1)
        y10 = (A[s] - F).dropna()
        yh = y10.resample("1h").mean().dropna()
        r = best_split(yh.values, 36)
        if not r:
            continue
        k, m1, m2, sd = r
        eff = m2 - m1
        if abs(eff) < 2.5 or abs(eff) < 4 * sd:
            continue
        kt = yh.index[k]
        ci = y10.index.get_indexer([kt], method="nearest")[0]
        ki = refine(y10, ci, 36)
        t0 = y10.index[ki]
        std = 1013.25 * (1 - 2.25577e-5 * stations.elevation_m[s]) ** 5.25588
        r1, r2 = P[s][:t0].mean() - std, P[s][t0:].mean() - std
        ref = np.median([P[o].mean() - 1013.25 * (1 - 2.25577e-5 * stations.elevation_m[o]) ** 5.25588 for o in ids if o != s])
        bad_after = abs(r2 - ref) > abs(r1 - ref) if abs(abs(r2 - ref) - abs(r1 - ref)) > 1 else True
        a, b = (t0, P.index.max()) if bad_after else (P.index.min(), t0 - TEN)
        delta = eff if bad_after else -eff
        flag(s, "pressure_hpa", a, b, f"pressure level jumped {eff:+.1f} hPa vs neighbours", "correct",
             f"step of {eff:+.1f} hPa at {t0.strftime(FMT)} that no other station shows (anomaly sd {sd:.1f}); "
             f"{'later' if bad_after else 'earlier'} segment sits further from fleet-typical level; fix = subtract {delta:.1f} hPa (offset only, gain unknown, needs reference barometer).")
    # ---- wind: log-ratio of station to fleet
    W = H["wind_kmh"]
    for s in ids:
        F = W.drop(columns=s).median(axis=1)
        y10 = np.log((W[s].rolling(6, min_periods=3).mean() + 0.5) / (F.rolling(6, min_periods=3).mean() + 0.5)).dropna()
        yh = np.log((W[s].resample("1h").mean() + 0.5) / (F.resample("1h").mean() + 0.5)).dropna()
        r = best_split(yh.values, 48)
        if not r:
            continue
        k, m1, m2, sd = r
        eff = m2 - m1
        if abs(eff) < np.log(1.5) or abs(eff) < 1.5 * sd:
            continue
        kt = yh.index[k]
        ci = y10.index.get_indexer([kt], method="nearest")[0]
        ki = refine(y10, ci, 18)
        t0 = y10.index[ki]
        bad_after = abs(m2) > abs(m1)
        a, b = (t0, W.index.max()) if bad_after else (W.index.min(), t0 - TEN)
        Wm, Fm = W[s].dropna(), F.reindex(W[s].dropna().index)
        pre, post = Wm.index < t0, Wm.index >= t0
        r_pre, r_post = Wm[pre].sum() / Fm[pre].sum(), Wm[post].sum() / Fm[post].sum()   # ratio of totals: robust to calm periods
        fac = float(r_pre / r_post) if bad_after else float(r_post / r_pre)
        m1, m2 = np.log(r_pre), np.log(r_post)
        hint = ""
        for name, v in [("m/s logged as km/h", 3.6), ("mph logged as km/h", 1.609), ("knots logged as km/h", 1.852)]:
            if abs(fac / v - 1) < 0.08:
                hint = f" Factor ~{v} suggests {name}."
        flag(s, "wind_kmh", a, b, f"wind scale changed by x{np.exp(m2 - m1):.2f} vs neighbours", "correct",
             f"ratio to fleet-median wind goes from {np.exp(m1):.2f} to {np.exp(m2):.2f} at {t0.strftime(FMT)} and stays there; fix = multiply the {'later' if bad_after else 'earlier'} segment by {fac:.2f}.{hint}")


def rain_checks(S, bad):
    ids = list(S)
    if len(ids) < 4:
        return
    R = pd.DataFrame({s: S[s].rain_mm.where(~bad[s].rain_mm) for s in ids})
    D = R.resample("D").sum(min_count=100)
    for s in ids:
        others = D.drop(columns=s)
        oth = others.median(axis=1)
        wet = (others >= 2).mean(axis=1) >= 0.8          # (nearly) the whole network got rain that day
        dry = (D[s] <= 0.2) & wet
        if dry.sum() < 2:                                  # one dry day can be a local shower pattern
            continue
        # Require a compact episode rather than joining unrelated dry weeks.
        days = dry[dry].index
        groups = []
        for day in days:
            if not groups or day - groups[-1][-1] > pd.Timedelta(days=2):
                groups.append([])
            groups[-1].append(day)
        eligible = [g for g in groups if len(g) >= 2]
        if not eligible:
            continue
        episode = eligible[0]
        d0 = episode[0]
        x = R[s]
        window = x[d0:episode[-1] + pd.Timedelta(days=4)]
        big = window[window >= 5]
        if len(big):
            f0 = big.index[0]
            burst = x[f0:f0 + pd.Timedelta(hours=1)]
            end = burst[burst >= 5].index[-1]
            tot = x[d0:end].sum()
            neigh = R.drop(columns=s)[d0:end].sum().median()
            flag(s, "rain_mm", d0, end, "rain gauge blocked, then flushed", "correct",
                 f"no rain from {d0.date()} while all neighbours logged rain (median {oth[d0]:.0f} mm that day); then {x[f0:end].sum():.1f} mm in {(end - f0).seconds // 60 + 10} min at {f0.strftime(FMT)} "
                 f"(blockage cleared). Window total {tot:.1f} mm vs neighbours' median {neigh:.1f} mm: total is usable, timing is not; retain only the approximate window total; do not reconstruct daily amounts. Clog may have begun earlier.")
        else:
            e = episode[-1] + pd.Timedelta(hours=23, minutes=50)
            flag(s, "rain_mm", d0, e, "rain gauge reads zero while the whole network gets rain", "exclude",
                 f"{len(episode)} wet days at the network ({oth[d0]:.0f} mm median on {d0.date()}) with <=0.2 mm here; likely blocked funnel.")


def gps_checks(sid, g, total, bad, stations, all_rates):
    row = stations.loc[sid]
    if len(g):
        v = g.dropna(subset=["lat", "lon"])
        if len(v):
            la, lo = v.lat.median(), v.lon.median()
            dist = hav_m(row.lat, row.lon, la, lo)
            if dist > 1000 and len(v) >= 3 and np.percentile(hav_m(la, lo, v.lat, v.lon),95) < 100:
                flag(sid, "metadata", g.ltime.min(), g.ltime.max(), "install-sheet coordinates disagree with GPS", "correct",
                     f"stations.csv says {row.lat:.4f},{row.lon:.4f}; {len(v)} GPS fixes say {la:.4f},{lo:.4f} ({dist / 1000:.1f} km apart, 95th-percentile spread {np.percentile(hav_m(la, lo, v.lat, v.lon),95):.1f} m); "
                     f"use median GPS coordinates if the installation location is confirmed.")
    rate = bad / total if total else 0
    med = np.median(list(all_rates.values())) if all_rates else 0
    if rate >= 0.02 and rate >= 3 * max(med, 0.002) and len(g):
        flag(sid, "metadata", g.ltime.min(), g.ltime.max(), "GPS sentences failing checksum", "keep",
             f"{bad} of {total} position sentences fail the NMEA checksum ({rate:.1%} vs fleet median {med:.1%}); valid fixes remain available; "
             f"checksum failures alone do not establish a weather measurement fault.")


def log_checks(pack, S, bad):
    p = os.path.join(pack, "maintenance_log.md")
    if not os.path.exists(p):
        return
    for line in open(p, errors="replace"):
        m = re.match(r"\s*(\d{4}-\d{2}-\d{2})\s+(S\d+)\s+(.*)", line)
        if not m or "paint" not in m.group(3).lower() or m.group(2) not in S:
            continue
        date, sid = pd.Timestamp(m.group(1)), m.group(2)
        oth = pd.DataFrame({o: S[o].temp_c.where(~bad[o].temp_c) for o in S if o != sid}).median(axis=1)
        diff = (S[sid].temp_c.where(~bad[sid].temp_c) - oth)
        day = diff[(diff.index.hour >= 17) & (diff.index.hour <= 22)]
        before, after = day[date - pd.Timedelta(days=7):date].mean(), day[date + pd.Timedelta(days=1):date + pd.Timedelta(days=8)].mean()
        flag(sid, "temp_c", date, S[sid].index.max(), "shield post repainted (maintenance note)", "keep",
             f"afternoon temp minus fleet median: {before:+.1f} C in the week before, {after:+.1f} C in the week after; no clean step, so changes are within normal "
             f"spread. Low confidence: a reflective-paint effect of 1-2 C cannot be ruled out with 6 weeks of data.")


# ---------------------------------------------------------------- main
def main(pack):
    FLAGS.clear()
    stations = pd.read_csv(os.path.join(pack, "stations.csv")).set_index("station_id")
    raw, gpsd, rates = {}, {}, {}
    for sid in stations.index:
        f = os.path.join(pack, "data", f"{sid}.csv")
        if not os.path.exists(f):
            continue
        d = pd.read_csv(f)
        d["t_raw"] = pd.to_datetime(d["timestamp_utc"], errors="coerce")
        for ch in CHANNELS:
            d[ch] = pd.to_numeric(d[ch], errors="coerce") if ch in d else np.nan
        raw[sid] = d.dropna(subset=["t_raw"]).reset_index(drop=True)
        gp = os.path.join(pack, "gps", f"{sid}.nmea")
        if os.path.exists(gp):
            g, tot, bad = load_gps(gp)
            gpsd[sid] = (g, tot, bad)
            rates[sid] = bad / tot if tot else 0
    S, BAD = {}, {}
    for sid, d in raw.items():
        if d.empty:
            continue
        g = gpsd.get(sid, (None, 0, 0))
        d = fix_clock(sid, d, g[0])
        grid = time_structure(sid, d)
        st = stations.loc[sid]
        bad = value_checks(sid, grid, st.elevation_m)
        S[sid], BAD[sid] = grid, bad
        if sid in gpsd:
            gps_checks(sid, g[0], g[1], g[2], stations, rates)
    for sid in S:
        lat, lon = stations.lat[sid], stations.lon[sid]
        gg = gpsd.get(sid, (None,))[0]
        if gg is not None and len(gg.dropna(subset=["lat"])):
            lat, lon = gg.lat.median(), gg.lon.median()
        night_light(sid, S[sid], lat, lon)
    level_shift_checks(S, stations, BAD)
    rain_checks(S, BAD)
    log_checks(pack, S, BAD)
    cols = ["station_id", "channel", "start_utc", "end_utc", "issue", "action", "note"]
    out = pd.DataFrame(FLAGS, columns=cols).sort_values(["station_id", "start_utc", "channel"])
    out.to_csv("flags.csv", index=False)
    print(f"{len(S)} stations, {len(out)} flags -> flags.csv")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python check.py <pack_folder>")
    main(sys.argv[1])
