"""Track wind-cloth purpose, rig, material condition and one-at-a-time mounting."""
from runtime.errors import BusinessError

from domain.input import boolean, choice, code, integer, require_row, transition
from domain.shore_map import PURPOSES, RIGS


def cloth(conn,key):
    return require_row(conn.execute("SELECT * FROM wind_cloths WHERE code=?",(key,)).fetchone(),
                       "Wind cloth inventory record not found")


def gust(data,key):
    value=data.get(key)
    if type(value) not in {int,float} or not .1<=value<=50:
        raise BusinessError(f"{key} must be a finite positive reading to 50",400)
    return float(value)


def register(conn,data):
    key=code(data,"cloth")
    purpose=choice(data,"purpose",PURPOSES)
    rig=choice(data,"rig",RIGS)
    total=gust(data,"max_gust")
    side=gust(data,"max_crosswind")
    if side>total:
        raise BusinessError("Crosswind ceiling cannot exceed total cloth gust ceiling")
    conn.execute("INSERT INTO wind_cloths(code,purpose,max_gust,max_crosswind,rig_family,state) VALUES(?,?,?,?,?,'stored')",
                 (key,purpose,total,side,rig))
    return cloth(conn,key)


def latest(conn,key):
    row=conn.execute("SELECT * FROM cloth_checks WHERE cloth=? ORDER BY observed DESC,reference LIMIT 1",(key,)).fetchone()
    return dict(row) if row else None


def inspect(conn,data):
    item=cloth(conn,code(data,"cloth"))
    version=integer(data,"version",minimum=1)
    if item["version"]!=version or item["state"]=="mounted":
        raise BusinessError("Physical cloth version changed or is still mounted")
    hardware=choice(data,"rig",RIGS)
    if hardware!=item["rig_family"]:
        raise BusinessError("Cloth inspection must use its registered mount family")
    dry=boolean(data,"fabric_dry")
    verified=boolean(data,"mount_fit")
    now=integer(data,"observed")
    before=latest(conn,item["code"])
    if before and now<=before["observed"]:
        raise BusinessError("Repeat cloth inspection must follow the earlier observation")
    key=code(data,"reference")
    conn.execute("INSERT INTO cloth_checks VALUES(?,?,?,?,?,?)",(key,item["code"],now,hardware,verified,dry))
    holding="stored" if dry and verified else "held"
    conn.execute("UPDATE wind_cloths SET state=?,version=version+1 WHERE code=?",(holding,item["code"]))
    transition(conn,item["code"],"cloth-inspected",holding)
    return {"cloth":cloth(conn,item["code"]),"proof":latest(conn,item["code"])}


def clearance(conn,current,as_of):
    proof=latest(conn,current["code"])
    if current["state"]!="stored" or not proof or not (proof["fit"] and proof["fabric_dry"]):
        raise BusinessError("Cloth needs a currently dry same-rig witness")
    if not 0<=as_of-proof["observed"]<=7200:
        raise BusinessError("Cloth witness is stale or not yet observed at this time")
    return proof


def compatible(current,point):
    if current["purpose"] not in point["uses"]:
        return "wrong_cloth_purpose"
    if current["rig_family"] not in point["rigs"]:
        return "wrong_mount_family"
    return None


def use(conn,key,as_of):
    current=cloth(conn,key)
    clearance(conn,current,as_of)
    conn.execute("UPDATE wind_cloths SET state='mounted',version=version+1 WHERE code=?",(key,))
    transition(conn,key,"cloth-mounted","signed alternative position")
    return cloth(conn,key)


def restore(conn,key,retained):
    current=cloth(conn,key)
    if current["state"]!="mounted":
        raise BusinessError("This cloth is not actively assigned for recovery")
    condition="stored" if retained else "held"
    conn.execute("UPDATE wind_cloths SET state=?,version=version+1 WHERE code=?",(condition,key))
    transition(conn,key,"cloth-recovered",condition)
    return cloth(conn,key)


def inventory(conn,data):
    use=data.get("purpose")
    if use is not None:
        use=choice(data,"purpose",PURPOSES)
    output=[]
    for row in conn.execute("SELECT * FROM wind_cloths ORDER BY code LIMIT 100"):
        if use is not None and row["purpose"]!=use:
            continue
        output.append({**dict(row),"witness":latest(conn,row["code"])})
    return {"cloths":output}


def cloth_conditions(conn,data):
    current=cloth(conn,code(data,"cloth"))
    moment=integer(data,"as_of")
    try:
        evidence=clearance(conn,current,moment)
    except BusinessError as error:
        return {"cloth":current["code"],"eligible":False,"ground_hold":str(error),"state":current["state"]}
    return {"cloth":current["code"],"eligible":True,"witness":evidence["reference"],"version":current["version"]}


def renewal_queue(conn,data):
    moment=integer(data,"as_of")
    list_cut=[]
    for item in inventory(conn,{})["cloths"]:
        if item["state"]=="mounted":
            continue
        condition=cloth_conditions(conn,{"cloth":item["code"],"as_of":moment})
        if not condition["eligible"]:
            list_cut.append(condition)
    return {"waiting_on_cloth":list_cut}


def material_card(conn,data):
    item=cloth(conn,code(data,"cloth"))
    started=integer(data,"as_of")
    checks=[dict(row) for row in conn.execute(
        """
        SELECT reference,observed,rig_family,fit,fabric_dry FROM cloth_checks
        WHERE cloth=? AND observed<=? ORDER BY observed DESC LIMIT 12
        """,(item["code"],started),
    )]
    mounts=[dict(row) for row in conn.execute(
        """
        SELECT d.code,d.starts,d.ends,d.state,s.destination FROM stage_dockets d
        LEFT JOIN reshuffle_signatures s ON s.docket=d.code
        WHERE d.cloth=? ORDER BY d.starts DESC LIMIT 10
        """,(item["code"],),
    )]
    return {"cloth":item,"checked_before":started,"fit_witnesses":checks,"mounting_agenda":mounts}


def latest_witness(conn,data):
    key=code(data,"cloth")
    item=cloth(conn,key)
    proof=latest(conn,key)
    return {"cloth":key,"state":item["state"],"paper":proof["reference"] if proof else None}
