"""Seed the fictional bayside cloth stage, site limits, weather and historical outcomes."""
from runtime.errors import BusinessError

from domain import position_ranking, shore_map, stage_handoffs

CLOTH="HARBOR-01"
FRAME="RACK-A"
SPARE="RACK-B"
FRAMES=(("RACK-A","贝棚导轨甲","rail"),("RACK-B","贝棚导轨乙","rail"))
TIME=26500
FAVORED="SHELL-SCREEN"
PLACES=(
    ("SHELL-SCREEN","WEST-BANK","贝棚主位",90,24,"baffle","backdrop","rail",9),
    ("SHELL-CORNER","WEST-BANK","贝棚角位",90,10,"open","backdrop","rail",5),
    ("TIDE-LANE","EAST-QUAY","潮阶备场",95,32,"baffle","backdrop","rail",7),
    ("TIDE-ARROW","EAST-QUAY","潮阶路签",10,40,"open","directional","stand",6),
)


def seed(conn):
    for key,sector,label,heading,capacity,shelter,purpose,rig,success in PLACES:
        conn.execute("INSERT OR IGNORE INTO shore_positions VALUES(?,?,?,?,?,?,'ready',1)",
                     (key,sector,label,heading,capacity,shelter))
        conn.execute("INSERT OR IGNORE INTO post_uses VALUES(?,?)",(key,purpose))
        conn.execute("INSERT OR IGNORE INTO position_rigs VALUES(?,?)",(key,rig))
        conn.executemany("INSERT OR IGNORE INTO stage_observations VALUES(?,?,?,?,?,?)",
            [(f"ARCH-{key}-{ix}",key,purpose,16000+ix*530,6+ix%3,int(ix<success)) for ix in range(10)],
        )
    for row in (("WX-W1","WEST-BANK",27000,33000,25000,90,8,1),
                ("WX-E1","EAST-QUAY",27000,33000,25000,90,9,1)):
        conn.execute("INSERT OR IGNORE INTO wind_bulletins VALUES(?,?,?,?,?,?,?,?)",row)
    conn.execute("INSERT OR IGNORE INTO wind_cloths VALUES(?, 'backdrop',14,8,'rail','stored',1)",(CLOTH,))
    conn.execute("INSERT OR IGNORE INTO wind_cloths VALUES('WAY-ARROW','directional',11,6,'stand','held',1)")
    conn.execute("INSERT OR IGNORE INTO cloth_checks VALUES('WEAVE-CHECK',?,25200,'rail',1,1)",(CLOTH,))
    for key,label,rig in FRAMES:
        conn.execute("INSERT OR IGNORE INTO mount_frames VALUES(?,?,?,'available',1)",(key,label,rig))
    conn.execute("INSERT OR IGNORE INTO frame_checks VALUES('FRAME-CHECK-A',?,25800,'rail',1)",(FRAME,))
    conn.execute("INSERT OR IGNORE INTO frame_checks VALUES('FRAME-CHECK-B',?,25800,'rail',1)",(SPARE,))
    # One archived pairing: HARBOR-01 held on frame RACK-A at the quay, so the
    # quote desk has actual mounting history to judge new pairs against.
    conn.execute("INSERT OR IGNORE INTO mount_records VALUES(?,?,?,?,?,?,?,?,?,?)",
        ("MOUNT-ARCH-1",None,CLOTH,FRAME,"TIDE-LANE","WX-E1",25000,"normal","performance",9))
    return {"registered_points":len(PLACES),"archives":40,"current_wind_windows":2,"mount_frames":len(FRAMES)}


def docket_form(key="SHOW-28000",crowd=18):
    return {"docket":key,"cloth":CLOTH,"starts":28000,"ends":30000,"crowd":crowd,"origin_sector":"WEST-BANK"}


def witness_form(dest="TIDE-LANE",bulletin="WX-E1",key="SHOW-28000",evidence="FIELD-NOTE"):
    return {"docket":key,"destination":dest,"bulletin":bulletin,"witness":evidence,"observed":26300,
            "fitting_purpose":"backdrop","verified_available":True}


def demo(conn):
    entry=stage_handoffs.open_docket(conn,docket_form())
    ahead=position_ranking.reflow(conn,{"docket":entry["code"],"quote":"FIRST-RUN","as_of":TIME,"limit":5})
    shore_map.obstruction(conn,{"code":"UNPLANNED","position":FAVORED,"starts":27600,"ends":30200,"occupants":10})
    stale=position_ranking.compare_quote(conn,{"quote":"FIRST-RUN","as_of":TIME})
    active=position_ranking.reflow(conn,{"docket":entry["code"],"quote":"REVISION-RUN","as_of":TIME,"limit":5})
    stage_handoffs.attest(conn,witness_form())
    blocked=""
    try:
        stage_handoffs.sign(conn,{"signature":"FIRST-SIGN","quote":ahead["quote"],"destination":"TIDE-LANE",
                                 "as_of":TIME,"witness":"FIELD-NOTE"})
    except BusinessError as exc:
        blocked=str(exc)
    signed=stage_handoffs.sign(conn,{"signature":"FINAL-SIGN","quote":active["quote"],"destination":"TIDE-LANE",
                                     "as_of":TIME,"witness":"FIELD-NOTE"})
    performed=stage_handoffs.close(conn,{"docket":entry["code"],"happened":30000,"reference":"REAL-STAGE",
                                          "turnout":17,"retained":True})
    return {"before":ahead["options"],"changed":stale["removed"],"stale_guard":blocked,
            "signed":signed,"feedback":performed}
