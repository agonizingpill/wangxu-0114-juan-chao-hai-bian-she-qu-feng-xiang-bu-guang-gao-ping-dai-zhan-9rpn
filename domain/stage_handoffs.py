"""Verify site witnesses, bind fallback positions and observe what actually performed."""
from runtime.errors import BusinessError

from domain import cloth_ledger, mount_frames, position_ranking, shore_map, wind_windows
from domain.input import boolean, choice, code, integer, require_row, transition


def open_docket(conn,data):
    key=code(data,"docket")
    cloth=cloth_ledger.cloth(conn,code(data,"cloth"))
    first,last=integer(data,"starts"),integer(data,"ends")
    if not 300<=last-first<=7200:
        raise BusinessError("A staged display window must span five minutes to two hours")
    size=integer(data,"crowd",minimum=1,maximum=100)
    origin=code(data,"origin_sector")
    if not shore_map.public_map(conn,{"sector":origin})["positions"]:
        raise BusinessError("Original performance sector must be on the venue map")
    conn.execute("INSERT INTO stage_dockets(code,cloth,starts,ends,crowd,origin_sector) VALUES(?,?,?,?,?,?)",
                 (key,cloth["code"],first,last,size,origin))
    transition(conn,key,"staged-docket-opened",cloth["code"])
    return position_ranking.docket(conn,key)


def marker(conn,key):
    return require_row(conn.execute("SELECT * FROM field_markers WHERE code=?",(key,)).fetchone(),
                       "Physical position witness not found")


def attest(conn,data):
    key=code(data,"witness")
    showing=position_ranking.docket(conn,code(data,"docket"))
    if showing["state"]!="waiting":
        raise BusinessError("New physical witness belongs to a waiting display")
    location=shore_map.point(conn,code(data,"destination"))
    stamp=code(data,"bulletin")
    purpose=choice(data,"fitting_purpose",shore_map.PURPOSES)
    observed=integer(data,"observed")
    current,_=wind_windows.select(conn,location["sector"],showing["starts"],showing["ends"],observed)
    if not current or current["code"]!=stamp:
        raise BusinessError("Use the actual wind bulletin covering this place and show window")
    if observed>=showing["starts"]:
        raise BusinessError("Physical position witness must precede the show opening")
    if purpose not in location["uses"]:
        raise BusinessError("Field witness claims a purpose the site does not support")
    flag=boolean(data,"verified_available")
    conn.execute("INSERT INTO field_markers VALUES(?,?,?,?,?,?,?)",
                 (key,showing["code"],location["code"],stamp,observed,flag,purpose))
    return marker(conn,key)


def sign(conn,data):
    identifier=code(data,"signature")
    from_quote=position_ranking.quote(conn,code(data,"quote"))
    docket=position_ranking.docket(conn,from_quote["docket"])
    position=code(data,"destination")
    when=integer(data,"as_of")
    if when<from_quote["as_of"]:
        raise BusinessError("Cannot sign before this proposal was prepared")
    draft=next((row for row in from_quote["options"] if row["position"]==position),None)
    if not draft:
        raise BusinessError("Choose an actual quoted alternative position")
    try:
        active,_,checksum=position_ranking.candidates(conn,docket,when)
    except BusinessError as error:
        # A late mount record can hold the cloth after this quote was prepared;
        # the old paper still cannot be signed, it has to be recomputed.
        if error.code!="business_rule":
            raise
        raise BusinessError("Wind, occupancy or cloth conditions changed; recompute the route") from error
    if checksum!=from_quote["snapshot"] or position not in {row["position"] for row in active}:
        raise BusinessError("Wind, occupancy or cloth conditions changed; recompute the route")
    proof=marker(conn,code(data,"witness"))
    actual=cloth_ledger.cloth(conn,docket["cloth"])
    same=(proof["docket"],proof["destination"],proof["bulletin"],proof["fitting_purpose"])
    if same!=(docket["code"],position,draft["bulletin"],actual["purpose"]) or not proof["verified_available"]:
        raise BusinessError("The field witness must match this available position, current wind and cloth purpose")
    if not 0<=when-proof["observed"]<=900:
        raise BusinessError("On-site witness must be current within fifteen minutes")
    chosen=None
    if mount_frames.frames_registered(conn):
        chosen=mount_frames.choose_frame(conn,actual["code"],shore_map.point(conn,position),
                                         draft["gust"],data.get("frame"))
        mount_frames.attach(conn,chosen["code"])
    cloth_ledger.use(conn,actual["code"],when)
    conn.execute("INSERT INTO reshuffle_signatures VALUES(?,?,?,?,?,?,?)",
                 (identifier,docket["code"],position,from_quote["quote"],proof["code"],when,
                  chosen["code"] if chosen else None))
    conn.execute("UPDATE stage_dockets SET state='confirmed' WHERE code=?",(docket["code"],))
    transition(conn,docket["code"],"display-signed",identifier)
    return {"docket":docket["code"],"destination":position,"signature":identifier,
            "frame":chosen["code"] if chosen else None,"state":"confirmed"}


def close(conn,data):
    current=position_ranking.docket(conn,code(data,"docket"))
    if current["state"]!="confirmed":
        raise BusinessError("An actual signed position is required before collecting feedback")
    accepted=conn.execute("SELECT * FROM reshuffle_signatures WHERE docket=?",(current["code"],)).fetchone()
    stamp=integer(data,"happened")
    if stamp<current["starts"]:
        raise BusinessError("Physical findings cannot precede the planned opening")
    reference=code(data,"reference")
    turnout=integer(data,"turnout",maximum=current["crowd"])
    kept=boolean(data,"retained")
    evidence=position_ranking.quote(conn,accepted["quote"])
    selected=next(entry for entry in evidence["options"] if entry["position"]==accepted["destination"])
    if accepted["frame"]:
        outcome=data.get("mount_outcome","normal")
        mount_frames.record_performance(conn,{
            "reference":f"MOUNT-{reference}","docket":current["code"],"cloth":current["cloth"],
            "frame":accepted["frame"],"position":accepted["destination"],
            "bulletin":selected["bulletin"],"observed":stamp,"gust":selected["gust"],
            "outcome":outcome,"source":"performance",
        })
        mount_frames.settle(conn,accepted["frame"],kept and outcome=="normal")
    position_ranking.add_observation(conn,{
        "reference":f"EDGE-{reference}","position":accepted["destination"],
        "purpose":cloth_ledger.cloth(conn,current["cloth"])["purpose"],
        "seen_at":stamp,"gust":selected["gust"],"retained":kept,
    })
    cloth_ledger.restore(conn,current["cloth"],kept)
    conn.execute("INSERT INTO stage_clearances VALUES(?,?,?,?,?)",(current["code"],reference,stamp,turnout,kept))
    conn.execute("UPDATE stage_dockets SET state='closed' WHERE code=?",(current["code"],))
    transition(conn,current["code"],"stage-recovered",reference)
    return {"docket":current["code"],"condition":"stored" if kept else "held","reference":reference,"turnout":turnout}


def dossier(conn,data):
    key=code(data,"docket")
    current=position_ranking.docket(conn,key)
    issued=conn.execute("SELECT * FROM reshuffle_signatures WHERE docket=?",(key,)).fetchone()
    feedback=conn.execute("SELECT * FROM stage_clearances WHERE docket=?",(key,)).fetchone()
    return {"docket":current,"assignment":dict(issued) if issued else None,
            "feedback":dict(feedback) if feedback else None}


def revoke_waiting(conn,data):
    current=position_ranking.docket(conn,code(data,"docket"))
    if current["state"]!="waiting":
        raise BusinessError("Only a waiting display can be withdrawn without a recovery witness")
    conn.execute("UPDATE stage_dockets SET state='cancelled' WHERE code=?",(current["code"],))
    transition(conn,current["code"],"performance-cancelled",code(data,"reference"))
    return position_ranking.docket(conn,current["code"])


def sightline_status(conn,data):
    key=code(data,"docket")
    report=dossier(conn,{"docket":key})
    record=report["docket"]
    assignment=report["assignment"]
    blockers=[]
    if not assignment or record["state"]!="confirmed":
        blockers.append("no_current_signature")
    else:
        unit=shore_map.point(conn,assignment["destination"])
        if unit["state"]!="ready":
            blockers.append("position_"+unit["state"])
        wind,reason=wind_windows.select(conn,unit["sector"],record["starts"],record["ends"],integer(data,"as_of"))
        if not wind:
            blockers.append(reason)
        else:
            item=cloth_ledger.cloth(conn,record["cloth"])
            exposure=wind_windows.exposure(item,unit,wind)
            if exposure["wind_block"]:
                blockers.append(exposure["wind_block"])
    return {"docket":key,"active":not blockers,"state":record["state"],"blockers":blockers}
