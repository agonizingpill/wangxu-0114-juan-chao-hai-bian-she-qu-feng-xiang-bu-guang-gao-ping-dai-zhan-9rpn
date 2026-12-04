"""Track physical mount frames, cloth/frame pairings and their re-inspections."""
from hashlib import sha256

from runtime.dispatch import canonical
from runtime.errors import BusinessError

from domain.input import boolean, choice, code, integer, require_row, transition, value
from domain.shore_map import RIGS

OUTCOMES={"normal","slack"}
SOURCES={"performance","late_field"}
MATCH_GUST=3


def frame(conn,key):
    return require_row(conn.execute("SELECT * FROM mount_frames WHERE code=?",(key,)).fetchone(),
                       "Mount frame record not found")


def latest_check(conn,key):
    row=conn.execute("SELECT * FROM frame_checks WHERE frame=? ORDER BY observed DESC,reference LIMIT 1",
                     (key,)).fetchone()
    return dict(row) if row else None


def last_slack(conn,key):
    row=conn.execute(
        "SELECT * FROM mount_records WHERE frame=? AND outcome='slack' ORDER BY observed DESC,reference LIMIT 1",
        (key,)).fetchone()
    return dict(row) if row else None


def register(conn,data):
    key=code(data,"frame")
    label=value(data,"label",minimum=3)
    rig=choice(data,"rig",RIGS)
    conn.execute("INSERT INTO mount_frames VALUES(?,?,?,'available',1)",(key,label,rig))
    transition(conn,key,"mount-frame-registered",rig)
    return frame(conn,key)


def stock(conn,data):
    rig=data.get("rig")
    if rig is not None:
        rig=choice(data,"rig",RIGS)
    out=[]
    for row in conn.execute("SELECT * FROM mount_frames ORDER BY code LIMIT 100"):
        if rig is not None and row["rig_family"]!=rig:
            continue
        entry=dict(row)
        entry["state"]=_evidence_state(conn,row["code"])
        out.append({**entry,"check":latest_check(conn,row["code"]),
                    "last_slack":last_slack(conn,row["code"])})
    return {"frames":out}


def inspect(conn,data):
    item=frame(conn,code(data,"frame"))
    version=integer(data,"version",minimum=1)
    if item["version"]!=version or item["state"]=="in_use":
        raise BusinessError("Physical frame version changed or is still in use")
    if item["state"]=="withdrawn":
        raise BusinessError("A withdrawn mount frame cannot be re-inspected")
    hardware=choice(data,"rig",RIGS)
    if hardware!=item["rig_family"]:
        raise BusinessError("Frame inspection must use its registered mount family")
    fit=boolean(data,"mount_fit")
    now=integer(data,"observed")
    before=latest_check(conn,item["code"])
    if before and now<=before["observed"]:
        raise BusinessError("Repeat frame inspection must follow the earlier observation")
    key=code(data,"reference")
    conn.execute("INSERT INTO frame_checks VALUES(?,?,?,?,?)",(key,item["code"],now,hardware,fit))
    # A passing check clears this frame only when it post-dates the frame's own
    # slip.  A pairing slip still waiting on its cloth side keeps the frame held;
    # re-checking only the frame never unseals the pairing.
    slack=last_slack(conn,item["code"])
    cleared=fit and (slack is None or now>slack["observed"])
    holding=_evidence_state(conn,item["code"]) if cleared else "held"
    conn.execute("UPDATE mount_frames SET state=?,version=version+1 WHERE code=?",(holding,item["code"]))
    transition(conn,item["code"],"mount-frame-inspected",holding)
    return {"frame":frame(conn,item["code"]),"proof":latest_check(conn,item["code"])}


def _slack_cleared(conn,key):
    """Whether this frame's latest slip has been answered by a later fit witness."""
    slack=last_slack(conn,key)
    if not slack:
        return True
    proof=latest_check(conn,key)
    return bool(proof and proof["fit"] and proof["observed"]>slack["observed"])


def _has_unquealed_pairing_slip(conn,key):
    """A slip on this frame whose cloth side has not been re-checked."""
    for slack in conn.execute(
            "SELECT * FROM mount_records WHERE frame=? AND outcome='slack' ORDER BY observed",(key,)):
        if _checks_after(conn,"cloth",slack["cloth"],slack["observed"]) is None:
            return True
    return False


def _evidence_state(conn,key,ignore_claim=False):
    """Availability recomputed from records; the stored column is only a cache."""
    item=frame(conn,key)
    if item["state"]=="withdrawn":
        return "withdrawn"
    if item["state"]=="in_use" and not ignore_claim:
        return "in_use"
    if not _slack_cleared(conn,key):
        return "held"
    if _has_unquealed_pairing_slip(conn,key):
        return "held"
    return "available"


def released(conn,key):
    """Whether a bare frame may be borrowed, independent of any cloth."""
    item=frame(conn,key)
    if item["state"]=="withdrawn":
        return False,"frame_withdrawn"
    if item["state"]=="in_use":
        return False,"frame_in_use"
    if _evidence_state(conn,key)!="available":
        return False,"frame_recheck_pending"
    return True,None


def attach(conn,key):
    # Refresh the cached column from evidence before claiming the frame, so a
    # frame the cloth side just unsealed is lendable again.
    if _evidence_state(conn,key)!="available":
        raise BusinessError("Chosen mount frame is no longer available for lending")
    current=conn.execute("UPDATE mount_frames SET state='in_use',version=version+1 "
                         "WHERE code=? AND state IN ('available','held')",(key,)).rowcount
    if current!=1:
        raise BusinessError("Chosen mount frame is no longer available for lending")
    transition(conn,key,"mount-frame-borrowed","signed display")


def settle(conn,key,cleared):
    """Return a borrowed frame to the shelf; a failed mount leaves it held."""
    item=frame(conn,key)
    # A slip recorded during this collection already put the frame on hold.
    if item["state"]=="held":
        return item
    if item["state"]!="in_use":
        return item
    target=_evidence_state(conn,key,ignore_claim=True) if cleared else "held"
    conn.execute("UPDATE mount_frames SET state=?,version=version+1 WHERE code=?",(target,key))
    transition(conn,key,"mount-frame-returned",target)
    return frame(conn,key)


def _insert_record(conn,data):
    conn.execute("INSERT INTO mount_records VALUES(?,?,?,?,?,?,?,?,?,?)",
                 (data["reference"],data.get("docket"),data["cloth"],data["frame"],data["position"],
                  data["bulletin"],data["observed"],data["outcome"],data["source"],float(data["gust"])))
    if data["outcome"]=="slack":
        # Loose cloth holds the cloth; the suspect frame is also held instead
        # of being lent out again.
        cloth=conn.execute("SELECT * FROM wind_cloths WHERE code=?",(data["cloth"],)).fetchone()
        if cloth and cloth["state"]!="mounted":
            conn.execute("UPDATE wind_cloths SET state='held',version=version+1 WHERE code=?",(data["cloth"],))
        conn.execute("UPDATE mount_frames SET state='held',version=version+1 WHERE code=?",(data["frame"],))
        transition(conn,data["cloth"],"mount-cloth-slack",data["reference"])
        transition(conn,data["frame"],"mount-frame-slack",data["reference"])
    else:
        transition(conn,data["frame"],"mount-recorded-normal",data["reference"])


def record(conn,data):
    key=code(data,"reference")
    from domain import cloth_ledger, shore_map, wind_windows
    item=cloth_ledger.cloth(conn,code(data,"cloth"))
    hardware=frame(conn,code(data,"frame"))
    place=shore_map.point(conn,code(data,"position"))
    gust=data.get("gust")
    if type(gust) not in {int,float} or not 0<=gust<=50:
        raise BusinessError("gust must be a finite reading to fifty",400)
    outcome=choice(data,"outcome",OUTCOMES)
    source=choice(data,"source",SOURCES)
    observed=integer(data,"observed")
    if item["rig_family"]!=hardware["rig_family"] or hardware["rig_family"] not in place["rigs"]:
        raise BusinessError("Mounted cloth and frame must share this position's mount family")
    bulletin=code(data,"bulletin")
    wind=wind_windows.bulletin(conn,bulletin)
    if wind["sector"]!=place["sector"] or not wind["starts"]<=observed<=wind["ends"]:
        raise BusinessError("Mount record must fall inside this position's cited wind window")
    docket=data.get("docket")
    if docket is not None:
        docket=code(data,"docket")
        if not conn.execute("SELECT 1 FROM stage_dockets WHERE code=?",(docket,)).fetchone():
            raise BusinessError("Mount record docket not found")
    _insert_record(conn,{"reference":key,"docket":docket,"cloth":item["code"],"frame":hardware["code"],
                         "position":place["code"],"bulletin":bulletin,"observed":observed,
                         "gust":gust,"outcome":outcome,"source":source})
    return {"record":key,"cloth":item["code"],"frame":hardware["code"],"position":place["code"],
            "outcome":outcome,"source":source,"observed":observed}


def record_performance(conn,data):
    """Write the mount outcome observed when a signed display was collected."""
    _insert_record(conn,data)
    return data


def _checks_after(conn,kind,key,observed):
    if kind=="cloth":
        row=conn.execute(
            "SELECT * FROM cloth_checks WHERE cloth=? AND observed>? AND fit=1 AND fabric_dry=1 "
            "ORDER BY observed DESC,reference LIMIT 1",(key,observed)).fetchone()
    else:
        row=conn.execute(
            "SELECT * FROM frame_checks WHERE frame=? AND observed>? AND fit=1 "
            "ORDER BY observed DESC,reference LIMIT 1",(key,observed)).fetchone()
    return dict(row) if row else None


def _latest_pair_slack(conn,cloth_key,frame_key):
    row=conn.execute(
        "SELECT * FROM mount_records WHERE cloth=? AND frame=? AND outcome='slack' "
        "ORDER BY observed DESC,reference LIMIT 1",(cloth_key,frame_key)).fetchone()
    return dict(row) if row else None


def pairing_state(conn,cloth_key,frame_key,gust=None):
    """May this specific cloth/frame pairing be signed right now, and why not."""
    ok,reason=released(conn,frame_key)
    if not ok:
        return False,reason
    seal=_latest_pair_slack(conn,cloth_key,frame_key)
    if seal:
        if _checks_after(conn,"cloth",cloth_key,seal["observed"]) is None:
            return False,"pair_sealed_cloth_recheck"
        if _checks_after(conn,"frame",frame_key,seal["observed"]) is None:
            return False,"pair_sealed_frame_recheck"
        return True,None
    if conn.execute("SELECT 1 FROM mount_records WHERE cloth=? AND frame=? LIMIT 1",
                    (cloth_key,frame_key)).fetchone():
        return True,None
    # A never-tried pairing is judged on circumstantial evidence: each member
    # must carry a comparable normal mount, or a filed fit check, of its own.
    # A cloth that worked on one frame does not vouch for an untried frame.
    if _normal_for(conn,"frame",frame_key,gust)+_fit_checks(conn,"frame",frame_key)<1:
        return False,"pair_unproven"
    if _normal_for(conn,"cloth",cloth_key,gust)+_fit_checks(conn,"cloth",cloth_key)<1:
        return False,"pair_unproven"
    return True,None


def _normal_for(conn,member,key,gust):
    column="frame" if member=="frame" else "cloth"
    rows=conn.execute(f"SELECT gust FROM mount_records WHERE outcome='normal' AND {column}=?",
                      (key,)).fetchall()
    return sum(1 for row in rows if gust is None or abs(row["gust"]-gust)<=MATCH_GUST)


def _fit_checks(conn,member,key):
    if member=="frame":
        query="SELECT COUNT(*) AS n FROM frame_checks WHERE frame=? AND fit=1"
    else:
        query="SELECT COUNT(*) AS n FROM cloth_checks WHERE cloth=? AND fit=1 AND fabric_dry=1"
    return conn.execute(query,(key,)).fetchone()["n"]


def frames_registered(conn):
    return bool(conn.execute("SELECT 1 FROM mount_frames LIMIT 1").fetchone())


def matching_frames(conn,cloth_key,position):
    cloth=conn.execute("SELECT rig_family FROM wind_cloths WHERE code=?",(cloth_key,)).fetchone()
    if not cloth:
        return []
    family=cloth["rig_family"]
    if family not in position["rigs"]:
        return []
    return [dict(row) for row in conn.execute(
        "SELECT * FROM mount_frames WHERE rig_family=? AND state!='withdrawn' ORDER BY code",(family,))]


def position_block(conn,cloth_key,position,gust=None):
    """Explain why a display point has no safe frame for this cloth, or None."""
    if not frames_registered(conn):
        return None
    matching=matching_frames(conn,cloth_key,position)
    if not matching:
        return "no_mount_frame"
    unsafe=[]
    for item in matching:
        frame_ok,frame_reason=released(conn,item["code"])
        if not frame_ok:
            unsafe.append(frame_reason)
            continue
        pair_ok,pair_reason=pairing_state(conn,cloth_key,item["code"],gust)
        if not pair_ok:
            unsafe.append(pair_reason)
    if not unsafe:
        return None
    if len(unsafe)==len(matching):
        return unsafe[0]
    return None


def choose_frame(conn,cloth_key,position,gust=None,named=None):
    """Pick (or validate) the frame a signature will borrow."""
    matching=matching_frames(conn,cloth_key,position)
    if named is not None:
        item=frame(conn,named)
        if item["code"] not in {row["code"] for row in matching}:
            raise BusinessError("Chosen mount frame does not fit this cloth and display point")
        ok,reason=pairing_state(conn,cloth_key,item["code"],gust)
        if not ok:
            raise BusinessError(f"Chosen mount frame is not cleared for this cloth: {reason}",
                                code="mount_frame_unavailable")
        return item
    for item in matching:
        ok,_reason=pairing_state(conn,cloth_key,item["code"],gust)
        if ok:
            return item
    raise BusinessError("No cleared mount frame is available for this cloth; re-check the mounting list",
                        code="mount_frame_unavailable")


def recheck_queue(conn,data):
    moment=integer(data,"as_of")
    entries=[]
    for slack in conn.execute("SELECT * FROM mount_records WHERE outcome='slack' ORDER BY observed,reference"):
        slack=dict(slack)
        if (conn.execute("SELECT 1 FROM mount_records WHERE outcome='slack' AND cloth=? AND frame=? AND "
                         "(observed>? OR (observed=? AND reference>?)) LIMIT 1",
                         (slack["cloth"],slack["frame"],slack["observed"],slack["observed"],
                          slack["reference"])).fetchone()):
            continue  # a later slip for the same pair governs the seal
        cloth_after=_checks_after(conn,"cloth",slack["cloth"],slack["observed"])
        frame_after=_checks_after(conn,"frame",slack["frame"],slack["observed"])
        if cloth_after and frame_after:
            continue  # both sides re-checked after the slip: pairing released
        frame_control=any(row["outcome"]=="normal" and row["frame"]==slack["frame"]
                          and row["cloth"]!=slack["cloth"] and abs(row["gust"]-slack["gust"])<=MATCH_GUST
                          for row in conn.execute("SELECT * FROM mount_records"))
        cloth_control=any(row["outcome"]=="normal" and row["cloth"]==slack["cloth"]
                          and row["frame"]!=slack["frame"] and abs(row["gust"]-slack["gust"])<=MATCH_GUST
                          for row in conn.execute("SELECT * FROM mount_records"))
        if frame_control and not cloth_control:
            first,ground="cloth","the frame held normal mounts at a similar gust; this cloth did not hold elsewhere"
        elif cloth_control and not frame_control:
            first,ground="frame","the cloth held normal mounts at a similar gust; this frame did not"
        elif frame_control and cloth_control:
            first,ground="both","each member has a normal mount at a similar gust; compare the pairing itself"
        else:
            first,ground="both","no normal mount isolates the cloth or the frame at this gust; re-check both"
        still=[]
        if cloth_after is None:
            still.append("cloth")
        if frame_after is None:
            still.append("frame")
        entries.append({"pair":f"{slack['cloth']}+{slack['frame']}","cloth":slack["cloth"],
                        "frame":slack["frame"],"position":slack["position"],"bulletin":slack["bulletin"],
                        "gust":slack["gust"],"slipped_at":slack["observed"],"record":slack["reference"],
                        "inspect_first":first,"ground":ground,"still_needs":still})
    entries.sort(key=lambda row:(row["slipped_at"],row["pair"]))
    return {"as_of":moment,"recheck":entries}


def mount_evidence_digest(conn):
    """Fingerprint of slips and late records; a late one invalidates a quote."""
    rows=[[row["reference"],row["cloth"],row["frame"],row["observed"],row["outcome"],row["source"]]
          for row in conn.execute(
              "SELECT * FROM mount_records WHERE outcome='slack' OR source='late_field' "
              "ORDER BY reference")]
    return sha256(canonical(rows).encode()).hexdigest()
