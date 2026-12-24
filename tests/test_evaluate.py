"""Ausbreitungsmodell über Stockwerke: Strecken, Decken, Eichung, Hausfläche."""

import math

import numpy as np

from wifi_survey import evaluate as ev
from wifi_survey.models import (
    Crop,
    Floor,
    FoundPoint,
    Placement,
    Project,
    Scale,
    SurveyPoint,
    Transform,
    Wall,
)

PPM = 100.0   # 1 px = 1 cm


def floor(fid, level, walls=(), devices=(), ref=None, size=(2000, 2000)):
    return Floor(id=fid, name=fid, level=level, plan_id="p", crop=Crop(x=0, y=0, w=size[0], h=size[1]),
                 render_scale=1.0, image_w=size[0], image_h=size[1],
                 scale=Scale(a=(0, 0), b=(PPM, 0), length_m=1.0), walls=list(walls), devices=list(devices),
                 transform=Transform(), reference_floor=ref)


def wall(wid, x_m, y0_m=-5, y1_m=5, t_cm=24):
    return Wall(id=wid, a=(x_m * PPM, y0_m * PPM + 1000), b=(x_m * PPM, y1_m * PPM + 1000), thickness_px=t_cm)


def test_ceiling_factor():
    assert ev.ceiling_factor(0) == 0
    assert ev.ceiling_factor(1) == 1
    assert abs(ev.ceiling_factor(2) - 1.83) < 0.01 and abs(ev.ceiling_factor(3) - 2.38) < 0.01


def test_walls_count_on_the_floor_the_path_passes():
    # Strecke vom EG (x = 0 m) ins OG (x = 10 m): bis t ≈ 0,64 verläuft sie auf EG-Höhe
    eg = floor("eg", 0, walls=[wall("eg_nah", 2), wall("eg_fern", 8)])
    og = floor("og", 1, walls=[wall("og_nah", 2), wall("og_fern", 8)], ref="eg")
    b = ev.Building(Project(floors=[eg, og]))
    one = ev.LOSS_DB_PER_CM["hochlochziegel"] * 24
    src, dst = np.array([0.0, 10.0]), np.array([[10.0, 10.0]])
    d3, w, n = b.link(eg, src, og, dst)
    assert n == 1 and abs(d3[0] - math.hypot(10, ev.FLOOR_HEIGHT_M)) < 1e-9
    assert abs(w[0] - 2 * one) < 1e-6        # EG-Wand bei 2 m und OG-Wand bei 8 m
    d3, w, n = b.link(eg, src, eg, dst)
    assert n == 0 and abs(w[0] - 2 * one) < 1e-6       # im selben Stockwerk beide EG-Wände
    # nicht ausgerichtet: keine Verbindung zwischen den Stockwerken
    og2 = floor("og", 1)
    b2 = ev.Building(Project(floors=[eg, og2]))
    assert not b2.linked(eg, og2) and b2.linked(eg, eg)


def shelly(mac, rssi):
    return {"ip": "192.168.178.9", "id": f"shellyplus1-{mac}", "gen": 2, "model": "S", "app": "Plus1", "fw": "1",
            "status": {"rssi": rssi, "bssid": "02:12:37:9c:0f:b7"}, "scan": []}


def test_fit_recovers_ceiling_loss():
    # synthetische Messung: P0 −40 dBm, keine Wände, 10 dB je Decke
    def rssi(d, n):
        return round(-40 - 20 * math.log10(d) - 10 * n)
    ap = Placement(id="a", key="ap:0212379c0fb4", kind="ap", label="FRITZ!Box", pos=(500, 1000))
    eg_dev, og_dev, shellys = [], [], []
    for i, (dx, lvl) in enumerate([(2, 0), (4, 0), (6, 0), (0, 1), (3, 1), (5, 1), (7, 1)]):
        mac = f"aabbccddee{i:02x}"
        d3 = math.hypot(dx, lvl * ev.FLOOR_HEIGHT_M)
        shellys.append(shelly(mac, rssi(d3, lvl)))
        (og_dev if lvl else eg_dev).append(Placement(id=f"d{i}", key=f"shelly:{mac}", kind="shelly", label=f"S{i}",
                                                       pos=(500 + dx * PPM, 1000)))
    m = {"timestamp": "2026-10-30T08:00:00+00:00",
         "access_points": [{"name": "fritz.box", "mac": "02:12:37:9C:0F:B4",
                            "cells": [{"name": "AP:2G:0", "bssid": "02:12:37:9C:0F:B7", "band": "2.4"}]}],
         "clients": [], "shellys": shellys}
    eg = floor("eg", 0, devices=[ap, *eg_dev])
    og = floor("og", 1, devices=og_dev, ref="eg")
    p = Project(floors=[eg, og])
    base = ev.evaluate_building(p, m)
    mdl = base["model"]
    assert mdl["n"] == 7 and mdl["n_ceilings"] == 4
    assert abs(mdl["c"] - 10) < 1.5 and abs(mdl["p0"]["ap:0212379c0fb4"] + 40) < 1.5, mdl
    res = ev.evaluate_floor(p, og, m, base)
    assert set(res["_maps"]) == {"ap:0212379c0fb4", "best"}
    a = res["aps"][0]
    assert not a["same_floor"] and a["above"] is False and a["ceilings"] == 1 and a["pos"] == [500.0, 1000.0]
    # ohne Ausrichtung kommt die FRITZ!Box im OG nicht an
    og.reference_floor = None
    res = ev.evaluate_floor(Project(floors=[eg, og]), og, m)
    assert res["_maps"] == {} and any("Nicht ausgerichtet" in f["text"] for f in res["findings"])


def square(gap_m):
    """Raum 10 × 10 m (Wände 24 cm) mit einer Öffnung der Breite gap_m in der Südwand."""
    o, s = 500.0, 1000.0
    ws = [Wall(id="n", a=(o, o), b=(o + s, o), thickness_px=24), Wall(id="w", a=(o, o), b=(o, o + s), thickness_px=24),
          Wall(id="e", a=(o + s, o), b=(o + s, o + s), thickness_px=24)]
    half = (s - gap_m * PPM) / 2
    ws += [Wall(id="s1", a=(o, o + s), b=(o + half, o + s), thickness_px=24),
           Wall(id="s2", a=(o + s - half, o + s), b=(o + s, o + s), thickness_px=24)]
    return floor("f", 0, walls=ws)


def test_interior_mask_bridges_doors_and_falls_back_to_hull():
    gx, gy = np.meshgrid(np.arange(530, 1480, 20.0), np.arange(530, 1480, 20.0))
    inside, area = ev.interior_mask(square(1.0), PPM, gx, gy)
    assert area["source"] == "walls" and inside.mean() > 0.95 and area["outline"]
    inside, area = ev.interior_mask(square(8.0), PPM, gx, gy)      # Südwand fast ganz offen
    assert area["source"] == "hull" and inside.mean() > 0.95
    gx2, gy2 = np.meshgrid(np.arange(0, 400, 20.0), np.arange(0, 400, 20.0))
    inside, _ = ev.interior_mask(square(1.0), PPM, gx2, gy2)       # draußen
    assert not inside.any()


def test_interior_mask_includes_survey_points_and_found_places():
    # Dachgeschoss: nur Innenwände gezeichnet, gemessen wurde auch daneben (Dachgeschoss im Testhaus, 03.11.2026)
    f = floor("dg", 3, walls=[Wall(id="a", a=(500, 500), b=(900, 500), thickness_px=12),
                              Wall(id="b", a=(500, 500), b=(500, 900), thickness_px=12),
                              Wall(id="c", a=(900, 500), b=(900, 700), thickness_px=12)])
    gx, gy = np.meshgrid(np.arange(0, 2000, 20.0), np.arange(0, 2000, 20.0))
    at = lambda inside, x, y: bool(inside[int(y // 20), int(x // 20)])
    inside, area = ev.interior_mask(f, PPM, gx, gy)
    assert area["source"] == "hull" and not at(inside, 1300, 1300)
    f.survey = [SurveyPoint(id="s1", pos=(1300, 1300)), SurveyPoint(id="s2", pos=(1300, 600))]
    f.found = [FoundPoint(id="fd1", pos=(600, 1300), device="client:aabbccddeeff", ap="ap:1", rssi=-60)]
    inside, area = ev.interior_mask(f, PPM, gx, gy)
    assert area["source"] == "hull" and all(at(inside, x, y) for x, y in ((1300, 1300), (1300, 600), (600, 1300)))
    assert at(inside, 1000, 1000)                                  # Hülle über Wände und Punkte
    # geschlossener Raum: ein Messpunkt draußen (Balkon) zählt nur mit seinem Umkreis von 1 m
    g = square(1.0)
    g.survey = [SurveyPoint(id="s1", pos=(1800, 1000))]
    inside, area = ev.interior_mask(g, PPM, gx, gy)
    assert area["source"] == "walls" and at(inside, 1800, 1000) and at(inside, 1860, 1000) and not at(inside, 1680, 1000)


def test_outline_proposal_and_user_outline():
    g = square(1.0)
    g.walls.append(Wall(id="mid", a=(1000, 500), b=(1000, 1500), thickness_px=24))   # Innenwand teilt den Raum
    prop = ev.outline_proposal(g)
    assert prop["source"] == "walls" and len(prop["polygons"]) == 1, prop     # ein Umriss, nicht einer je Raum
    poly = np.array(prop["polygons"][0])
    assert len(poly) <= 10 and poly[:, 0].min() < 530 and poly[:, 0].max() > 1470, poly
    auto = ev.floor_area(g)
    assert auto["source"] == "walls" and 85 < auto["area_m2"] < 97, auto
    # eigener Umriss: nur die westliche Hälfte
    g.outline = [[(500, 500), (1000, 500), (1000, 1500), (500, 1500)]]
    gx, gy = np.meshgrid(np.arange(0, 2000, 20.0), np.arange(0, 2000, 20.0))
    inside, area = ev.interior_mask(g, PPM, gx, gy)
    assert area["source"] == "outline" and area["outline"] == [[[500, 500], [1000, 500], [1000, 1500], [500, 1500]]]
    assert inside[1000 // 20, 700 // 20] and not inside[1000 // 20, 1300 // 20]
    own = ev.floor_area(g)
    assert own["source"] == "outline" and 40 < own["area_m2"] < 48, own        # 5 × 10 m ohne Wände
    # Umriss über die Wände hinaus (Dachgeschoss ohne Außenwände): Raster reicht bis dorthin
    g.outline = [[(500, 500), (1900, 500), (1900, 1500), (500, 1500)]]
    assert ev.floor_area(g)["area_m2"] > own["area_m2"] + 80


def test_planning_without_measurement():
    router = Placement(id="r", key="manual:aa11", kind="ap", label="Router", pos=(500, 1000), role="master")
    rep = Placement(id="p", key="manual:bb22", kind="ap", label="Repeater", pos=(1500, 1000), role="slave", uplink="WLAN")
    tv = Placement(id="t", key="manual:cc33", kind="other", label="Fernseher", pos=(1000, 1000))
    f = square(1.0)
    f.devices = [router, rep, tv]
    p = Project(floors=[f])
    base = ev.evaluate_building(p, None)
    mdl = base["model"]
    assert mdl["n"] == 0 and mdl["p0"] == {"manual:aa11": ev.PRIOR_P0[0], "manual:bb22": ev.PRIOR_P0[0]}
    assert {a["key"]: (a["role"], a["uplink"], a["manual"]) for a in mdl["aps"]} == {
        "manual:aa11": ("master", None, True), "manual:bb22": ("slave", "WLAN", True)}
    assert any("Noch kein Messlauf" in x["text"] for x in base["findings"])
    assert not any("kein Gerät misst" in x["text"] for x in base["findings"])
    res = ev.evaluate_floor(p, f, None, base)
    assert set(res["_maps"]) == {"manual:aa11", "manual:bb22", "best"} and res["coverage"]["gut"] > 0
    assert res["measured_at"] is None and not any("nicht gefunden" in x["text"] for x in res["findings"])


def test_own_model_for_5ghz():
    # Rundgang: 2,4 GHz −40 dBm in 1 m und 8 dB je Decke, 5 GHz −47 dBm und 14 dB je Decke
    ap = Placement(id="a", key="ap:0212379c0fb4", kind="ap", label="FRITZ!Box", pos=(500, 1000))
    eg, og = floor("eg", 0, devices=[ap]), floor("og", 1, ref="eg")
    for i, (dx, lvl) in enumerate([(2, 0), (4, 0), (6, 0), (8, 0), (1, 1), (3, 1), (5, 1), (7, 1), (9, 1)]):
        d = math.hypot(dx, lvl * ev.FLOOR_HEIGHT_M)
        v24 = round(-40 - 20 * math.log10(d) - 8 * lvl)
        v5 = round(-47 - 20 * math.log10(d) - 14 * lvl)
        (og if lvl else eg).survey.append(SurveyPoint(id=f"s{i}", pos=(500 + dx * PPM, 1000),
                                                      aps={"ap:0212379c0fb4": {"2.4": v24, "5": v5}}))
    m = {"timestamp": "2026-11-04T08:00:00+00:00", "clients": [], "shellys": [],
         "access_points": [{"name": "fritz.box", "mac": "02:12:37:9C:0F:B4", "role": "master",
                            "cells": [{"name": "AP:2G:0", "bssid": "02:12:37:9C:0F:B7", "band": "2.4"},
                                      {"name": "AP:5G:0", "bssid": "02:12:37:9C:0F:B6", "band": "5"}]}]}
    p = Project(floors=[eg, og])
    base = ev.evaluate_building(p, m)
    mdl = base["model"]
    b5 = mdl["band5"]
    assert b5["n"] == 9 and abs(mdl["c"] - 8) < 2 and abs(b5["c"] - 14) < 2.5, (mdl["c"], b5)
    assert abs(b5["p0"]["ap:0212379c0fb4"] + 47) < 2 and mdl["has5"] == {"ap:0212379c0fb4": True}
    res = ev.evaluate_floor(p, og, m, base)
    assert set(res["_maps5"]) == {"ap:0212379c0fb4", "best"} and res["coverage5"] and res["shares5"]
    assert res["coverage5"]["gut"] < res["coverage"]["gut"]          # 5 GHz kommt durch die Decke schlechter an
    # Zugangspunkt ohne 5-GHz-Zelle: keine 5-GHz-Karte
    m["access_points"][0]["cells"] = m["access_points"][0]["cells"][:1]
    base = ev.evaluate_building(p, m)
    assert base["model"]["has5"] == {"ap:0212379c0fb4": False}
    res = ev.evaluate_floor(p, og, m, base)
    assert res["_maps5"] == {} and res["coverage5"] is None


def _names(m: dict, project: Project | None = None) -> ev._Names:
    return ev._Names(project or Project(), ev._measurement_index(m)[1])


def _ap(name: str, mac: str, role: str, uplink: str | None, cells: list[dict], **extra) -> dict:
    return {"name": name, "mac": mac, "role": role,
            "uplink": {"type": uplink} if uplink else None, "cells": cells, **extra}


def test_channel_findings_24ghz_channel_and_width():
    m_bad = {"access_points": [_ap("Box", "02:00:00:00:10:01", "master", None, [
        {"name": "AP:2G:0", "bssid": "02:00:00:00:10:02", "band": "2.4", "channel": 3, "width_mhz": 40, "utilization": 95},
    ])]}
    findings = ev.channel_findings(m_bad, _names(m_bad))
    assert len(findings) == 2
    assert all(f["level"] == "info" for f in findings)
    assert any("Kanal 3" in f["text"] and "überlappt" in f["text"] for f in findings)
    assert any("40 MHz" in f["text"] for f in findings)
    assert all("95" not in f["text"] and "%" not in f["text"] for f in findings)

    m_ok = {"access_points": [
        _ap("Box", "02:00:00:00:10:01", "master", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:10:02", "band": "2.4", "channel": 1, "width_mhz": 20, "utilization": 99}]),
        _ap("RepA", "02:00:00:00:10:11", "slave", "LAN", [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:10:12", "band": "2.4", "channel": 6, "width_mhz": None}]),
        _ap("RepB", "02:00:00:00:10:21", "slave", "LAN", [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:10:22", "band": "2.4", "channel": 11, "width_mhz": 20}]),
    ]}
    assert ev.channel_findings(m_ok, _names(m_ok)) == []

    # Kanal 13 überlappt nur mit 11 und ist hier erlaubt -> kein Hinweis
    m_13 = {"access_points": [_ap("Box", "02:00:00:00:10:01", "master", None, [
        {"name": "AP:2G:0", "bssid": "02:00:00:00:10:02", "band": "2.4", "channel": 13, "width_mhz": 20}])]}
    assert ev.channel_findings(m_13, _names(m_13)) == []


def test_channel_findings_same_channel_and_uplink_rules():
    # Master + LAN-Repeater auf gleichem Kanal -> ein Hinweis mit beiden Namen
    m_pair = {"access_points": [
        _ap("Box", "02:00:00:00:20:01", "master", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:02", "band": "2.4", "channel": 6}]),
        _ap("RepLan", "02:00:00:00:20:11", "slave", "LAN", [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:12", "band": "2.4", "channel": 6}]),
    ]}
    f = ev.channel_findings(m_pair, _names(m_pair))
    assert len(f) == 1 and f[0]["level"] == "info"
    assert "Box" in f[0]["text"] and "RepLan" in f[0]["text"] and "Kanal 6" in f[0]["text"]

    # Zwei LAN-Repeater auf demselben Kanal -> ein Hinweis
    m_two_lan = {"access_points": [
        _ap("RepA", "02:00:00:00:20:21", "slave", "LAN", [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:22", "band": "2.4", "channel": 11}]),
        _ap("RepB", "02:00:00:00:20:31", "slave", "LAN", [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:32", "band": "2.4", "channel": 11}]),
    ]}
    f2 = ev.channel_findings(m_two_lan, _names(m_two_lan))
    assert len(f2) == 1 and "RepA" in f2[0]["text"] and "RepB" in f2[0]["text"]

    # Unterschiedliche Kanäle -> kein Hinweis
    m_diff = {"access_points": [
        _ap("Box", "02:00:00:00:20:01", "master", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:02", "band": "2.4", "channel": 1}]),
        _ap("RepLan", "02:00:00:00:20:11", "slave", "LAN", [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:12", "band": "2.4", "channel": 6}]),
    ]}
    assert ev.channel_findings(m_diff, _names(m_diff)) == []

    # Per WLAN angebundener Repeater auf gleichem Kanal -> kein Hinweis
    m_wlan = {"access_points": [
        _ap("Box", "02:00:00:00:20:01", "master", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:02", "band": "2.4", "channel": 6},
            {"name": "AP:5G:0", "bssid": "02:00:00:00:20:03", "band": "5", "channel": 36, "width_mhz": 80}]),
        _ap("RepWlan", "02:00:00:00:20:41", "slave", "WLAN", [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:42", "band": "2.4", "channel": 6},
            {"name": "AP:5G:0", "bssid": "02:00:00:00:20:43", "band": "5", "channel": 36, "width_mhz": 80}]),
    ]}
    assert ev.channel_findings(m_wlan, _names(m_wlan)) == []

    # Unbekannte Anbindung auf gleichem Kanal -> kein Hinweis
    m_unknown = {"access_points": [
        _ap("Box", "02:00:00:00:20:01", "master", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:02", "band": "2.4", "channel": 6}]),
        _ap("RepUnknown", "02:00:00:00:20:51", "slave", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:20:52", "band": "2.4", "channel": 6}]),
    ]}
    assert ev.channel_findings(m_unknown, _names(m_unknown)) == []


def test_channel_findings_5ghz_80mhz_blocks():
    def pair(ch1, w1, ch2, w2):
        m = {"access_points": [
            _ap("Box", "02:00:00:00:30:01", "master", None, [
                {"name": "AP:5G:0", "bssid": "02:00:00:00:30:02", "band": "5", "channel": ch1, "width_mhz": w1}]),
            _ap("RepLan", "02:00:00:00:30:11", "slave", "LAN", [
                {"name": "AP:5G:0", "bssid": "02:00:00:00:30:12", "band": "5", "channel": ch2, "width_mhz": w2}]),
        ]}
        return ev.channel_findings(m, _names(m))

    f_hit = pair(36, 80, 44, 80)
    assert len(f_hit) == 1 and f_hit[0]["level"] == "info"
    assert "36–48" in f_hit[0]["text"] and "Box" in f_hit[0]["text"] and "RepLan" in f_hit[0]["text"]
    assert pair(36, 80, 52, 80) == []       # verschiedene Blöcke
    assert pair(36, 80, 44, None) == []     # Breite nicht bei beiden bekannt
    assert pair(36, 40, 44, 40) == []       # Breite unter 80 MHz
    f_same = pair(36, None, 36, None)
    assert len(f_same) == 1 and "Kanal 36" in f_same[0]["text"]


def test_channel_findings_noise_and_legacy_measurement():
    m_noisy = {"access_points": [
        _ap("Box", "02:00:00:00:40:01", "master", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:40:02", "band": "2.4", "channel": 1, "noise": -85},
            {"name": "AP:5G:0", "bssid": "02:00:00:00:40:03", "band": "5", "channel": 36, "noise": -80}]),
    ]}
    f = ev.channel_findings(m_noisy, _names(m_noisy))
    assert len(f) == 2 and all(x["level"] == "info" and "ungewöhnlich hohes Rauschen" in x["text"] for x in f)

    m_quiet = {"access_points": [
        _ap("Box", "02:00:00:00:40:01", "master", None, [
            {"name": "AP:2G:0", "bssid": "02:00:00:00:40:02", "band": "2.4", "channel": 1, "noise": -86},
            {"name": "AP:5G:0", "bssid": "02:00:00:00:40:03", "band": "5", "channel": 36, "noise": None}]),
    ]}
    assert ev.channel_findings(m_quiet, _names(m_quiet)) == []

    # Alter Messlauf ohne width_mhz, utilization, noise -> kein Fehler
    m_old = {"timestamp": "2026-10-01T08:00:00+00:00", "clients": [], "shellys": [],
             "access_points": [_ap("Box", "02:00:00:00:40:01", "master", None, [
                 {"name": "AP:2G:0", "bssid": "02:00:00:00:40:02", "band": "2.4", "channel": 6}])]}
    eg = floor("eg", 0, devices=[Placement(id="a", key="ap:020000004001", kind="ap", label="Box", pos=(500, 1000))])
    base = ev.evaluate_building(Project(floors=[eg]), m_old)
    assert not any("Kanal" in x["text"] or "Rauschen" in x["text"] for x in base["findings"])


def test_channel_findings_ordered_after_uplink_findings():
    box = Placement(id="a", key="ap:020000005001", kind="ap", label="Box", pos=(500, 1000))
    rep = Placement(id="b", key="ap:020000005011", kind="ap", label="Rep", pos=(700, 1000))
    eg = floor("eg", 0, devices=[box, rep])
    m = {"timestamp": "2026-12-21T08:00:00+00:00", "clients": [], "shellys": [],
         "access_points": [
             _ap("Box", "02:00:00:00:50:01", "master", None, [
                 {"name": "AP:2G:0", "bssid": "02:00:00:00:50:02", "band": "2.4", "channel": 3}]),
             _ap("Rep", "02:00:00:00:50:11", "slave", "WLAN", [
                 {"name": "AP:2G:0", "bssid": "02:00:00:00:50:12", "band": "2.4", "channel": 3}],
                 uplink_position={"2.4": "too_close"}),
         ],
         "mesh_links": [{"from": "02:00:00:00:50:01", "to": "02:00:00:00:50:11", "band": "2.4", "rssi": -30}]}
    texts = [x["text"] for x in ev.evaluate_building(Project(floors=[eg]), m)["findings"]]
    i_up = next(i for i, t in enumerate(texts) if "zu nah" in t)
    i_ch = next(i for i, t in enumerate(texts) if "Kanal 3" in t)
    assert i_up < i_ch


def test_roaming_summary_finding():
    box = Placement(id="a", key="ap:020000006001", kind="ap", label="Box", pos=(500, 1000))
    rep = Placement(id="b", key="ap:020000006011", kind="ap", label="Rep", pos=(1200, 1000))

    def build(n_sticky: int):
        eg_devs = [box, rep]
        og_devs = []
        shellys = []
        for i in range(n_sticky):
            mac = f"0200000061{i:02x}"
            shellys.append({"ip": "192.168.178.50", "id": f"shellyplus1-{mac}", "gen": 2, "model": "S",
                            "app": "Plus1", "fw": "1",
                            "status": {"rssi": -78, "bssid": "02:00:00:00:60:02"},
                            "scan": [{"bssid": "02:00:00:00:60:12", "rssi": -65}]})
            pl = Placement(id=f"s{i}", key=f"shelly:{mac}", kind="shelly", label=f"S{i}", pos=(800 + i * 50, 1000))
            (og_devs if i == 2 else eg_devs).append(pl)
        eg = floor("eg", 0, devices=eg_devs)
        og = floor("og", 1, devices=og_devs, ref="eg")
        m = {"timestamp": "2026-12-21T08:00:00+00:00", "clients": [], "shellys": shellys,
             "access_points": [
                 _ap("Box", "02:00:00:00:60:01", "master", None, [
                     {"name": "AP:2G:0", "bssid": "02:00:00:00:60:02", "band": "2.4", "channel": 1}]),
                 _ap("Rep", "02:00:00:00:60:11", "slave", "LAN", [
                     {"name": "AP:2G:0", "bssid": "02:00:00:00:60:12", "band": "2.4", "channel": 6}]),
             ]}
        return ev.evaluate_building(Project(floors=[eg, og]), m)["findings"]

    assert not any("Roaming:" in f["text"] for f in build(2))
    roam = [f for f in build(3) if "Roaming:" in f["text"]]
    assert len(roam) == 1 and roam[0]["level"] == "warn"
    assert "3 Shellys" in roam[0]["text"] and "−70 dBm" in roam[0]["text"] and "nichts um" in roam[0]["text"]


def test_band_coverage_finding():
    def run_case(offset_5: float, with_5: bool = True):
        ap = Placement(id="a", key="ap:020000007001", kind="ap", label="Box", pos=(1000, 1000))
        eg = square(1.0)
        eg.devices = [ap]
        cells = [{"name": "AP:2G:0", "bssid": "02:00:00:00:70:02", "band": "2.4", "channel": 1}]
        if with_5:
            cells.append({"name": "AP:5G:0", "bssid": "02:00:00:00:70:03", "band": "5", "channel": 36})
        # Über Messpunkte wird 5-GHz-Sendeleistung gezielt gesteuert
        if with_5:
            eg.survey = [
                SurveyPoint(id=f"s{i}", pos=(1000 + dx * PPM, 1000),
                            aps={"ap:020000007001": {"2.4": -40 - round(20 * math.log10(dx)),
                                                     "5": round(-40 + offset_5 - 20 * math.log10(dx))}})
                for i, dx in enumerate((2, 3, 4))
            ]
        m = {"timestamp": "2026-12-21T08:00:00+00:00", "clients": [], "shellys": [],
             "access_points": [_ap("Box", "02:00:00:00:70:01", "master", None, cells)]}
        p = Project(floors=[eg])
        return ev.evaluate_floor(p, eg, m)

    # 2,4 GHz gut/ausreichend >= 80 %, 5 GHz < 50 % -> Hinweis
    res_low = run_case(offset_5=-22.0)
    assert res_low["coverage"]["ausreichend"] >= 80 and res_low["coverage5"]["ausreichend"] < 50
    hits = [f for f in res_low["findings"] if f["text"].startswith("5 GHz:")]
    assert len(hits) == 1 and hits[0]["level"] == "info"

    # 5 GHz >= 50 % -> kein Hinweis
    res_ok = run_case(offset_5=-5.0)
    assert res_ok["coverage5"]["ausreichend"] >= 50
    assert not any(f["text"].startswith("5 GHz:") for f in res_ok["findings"])

    # Nur 2,4-GHz-Karte -> kein Hinweis
    res_no5 = run_case(offset_5=-22.0, with_5=False)
    assert res_no5["coverage5"] is None
    assert not any(f["text"].startswith("5 GHz:") for f in res_no5["findings"])

    # 2,4 GHz < 80 % -> kein Hinweis
    ap_weak = Placement(id="a", key="ap:020000007001", kind="ap", label="Box", pos=(1000, 1000))
    eg_weak = square(1.0)
    eg_weak.devices = [ap_weak]
    eg_weak.survey = [
        SurveyPoint(id=f"w{i}", pos=(1000 + dx * PPM, 1000),
                    aps={"ap:020000007001": {"2.4": -68 - round(20 * math.log10(dx)),
                                             "5": -80 - round(20 * math.log10(dx))}})
        for i, dx in enumerate((2, 3, 4))
    ]
    m_weak = {"timestamp": "2026-12-21T08:00:00+00:00", "clients": [], "shellys": [],
              "access_points": [_ap("Box", "02:00:00:00:70:01", "master", None, [
                  {"name": "AP:2G:0", "bssid": "02:00:00:00:70:02", "band": "2.4", "channel": 1},
                  {"name": "AP:5G:0", "bssid": "02:00:00:00:70:03", "band": "5", "channel": 36}])]}
    res_weak = ev.evaluate_floor(Project(floors=[eg_weak]), eg_weak, m_weak)
    assert res_weak["coverage"]["ausreichend"] < 80
    assert not any(f["text"].startswith("5 GHz:") for f in res_weak["findings"])
