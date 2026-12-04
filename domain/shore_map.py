"""Manage physical display points, stage capacity and current obstructions."""
from runtime.errors import BusinessError

from domain.input import choice, code, integer, require_row, rows, transition, value

PURPOSES={"backdrop","directional"}
RIGS={"rail","stand"}


def point(conn,key):
    info=require_row(conn.execute(
        "SELECT * FROM shore_positions WHERE code=?",(key,),
    ).fetchone(),"Sea-wall display point not found")
    info["uses"]=[row["purpose"] for row in conn.execute(
        "SELECT purpose FROM post_uses WHERE position=? ORDER BY purpose",(key,),
    )]
    info["rigs"]=[row["rig_family"] for row in conn.execute(
        "SELECT rig_family FROM position_rigs WHERE position=? ORDER BY rig_family",(key,),
    )]
    return info


def create(conn,data):
    key=code(data,"position")
    capacity=integer(data,"capacity",minimum=1,maximum=100)
    orientation=integer(data,"orientation",maximum=359)
    sector=code(data,"sector")
    shelter=choice(data,"shelter",{"open","baffle"})
    label=value(data,"label",minimum=3)
    uses=rows(data,"uses",2)
    rigs=rows(data,"rigs",2)
    if any(not isinstance(item,str) or item not in PURPOSES for item in uses) or len(set(uses))!=len(uses):
        raise BusinessError("Venue use set must contain recognized distinct uses")
    if any(not isinstance(item,str) or item not in RIGS for item in rigs) or len(set(rigs))!=len(rigs):
        raise BusinessError("Rig families must be recognized and distinct")
    conn.execute(
        "INSERT INTO shore_positions(code,sector,label,orientation,capacity,shelter,state) VALUES(?,?,?,?,?,?,'ready')",
        (key,sector,label,orientation,capacity,shelter),
    )
    conn.executemany("INSERT INTO post_uses VALUES(?,?)",[(key,use) for use in uses])
    conn.executemany("INSERT INTO position_rigs VALUES(?,?)",[(key,rig) for rig in rigs])
    return point(conn,key)


def set_state(conn,data):
    item=point(conn,code(data,"position"))
    state=choice(data,"state",{"ready","held","withdrawn"})
    version=integer(data,"version",minimum=1)
    if version!=item["version"]:
        raise BusinessError("Display position revision changed")
    if item["state"]=="withdrawn":
        raise BusinessError("A withdrawn performance point is permanently unavailable")
    conn.execute("UPDATE shore_positions SET state=?,version=version+1 WHERE code=?",(state,item["code"]))
    transition(conn,item["code"],"position-status",state)
    return point(conn,item["code"])


def occupied(conn,key,start,end):
    booked=conn.execute(
        """
        SELECT starts,ends,occupants AS crowd FROM site_obstructions
        WHERE position=? AND state='active' AND starts<? AND ends>?
        UNION ALL
        SELECT d.starts,d.ends,d.crowd FROM reshuffle_signatures s JOIN stage_dockets d ON d.code=s.docket
        WHERE s.destination=? AND d.state='confirmed' AND d.starts<? AND d.ends>?
        """,(key,end,start,key,end,start),
    )
    deltas={}
    for interval in booked:
        onset=max(start,interval["starts"])
        finish=min(end,interval["ends"])
        deltas[onset]=deltas.get(onset,0)+interval["crowd"]
        deltas[finish]=deltas.get(finish,0)-interval["crowd"]
    running=peak=0
    for stamp in sorted(deltas):
        running+=deltas[stamp]
        peak=max(peak,running)
    return peak


def obstruction(conn,data):
    key=code(data,"code")
    item=point(conn,code(data,"position"))
    start,end=integer(data,"starts"),integer(data,"ends")
    count=integer(data,"occupants",minimum=1,maximum=item["capacity"])
    if end<=start:
        raise BusinessError("Site occupancy must end after it starts")
    if occupied(conn,item["code"],start,end)+count>item["capacity"]:
        raise BusinessError("Occupancy and signed shows exceed this point's capacity")
    conn.execute("INSERT INTO site_obstructions VALUES(?,?,?,?,?,'active')",(key,item["code"],start,end,count))
    conn.execute("UPDATE shore_positions SET version=version+1 WHERE code=?",(item["code"],))
    transition(conn,item["code"],"temporary-occupancy",key)
    return {"obstruction":key,"declared_capacity":item["capacity"],"remaining":item["capacity"]-occupied(conn,item["code"],start,end)}


def clear(conn,data):
    key=code(data,"code")
    active=require_row(conn.execute("SELECT * FROM site_obstructions WHERE code=?",(key,)).fetchone(),
                       "Occupancy record not found")
    now=integer(data,"as_of")
    if active["state"]!="active" or now<active["starts"]:
        raise BusinessError("Only an already started occupancy record can be cleared")
    conn.execute("UPDATE site_obstructions SET state='cleared' WHERE code=?",(key,))
    conn.execute("UPDATE shore_positions SET version=version+1 WHERE code=?",(active["position"],))
    transition(conn,active["position"],"temporary-occupancy-cleared",key)
    return {"obstruction":key,"cleared":now}


def seats(conn,data):
    place=point(conn,code(data,"position"))
    start,end=integer(data,"starts"),integer(data,"ends")
    if start>=end:
        raise BusinessError("Capacity inquiry window must be ordered")
    used=occupied(conn,place["code"],start,end)
    return {"position":place["code"],"state":place["state"],"capacity":place["capacity"],
            "used":used,"remaining":max(0,place["capacity"]-used),"version":place["version"]}


def public_map(conn,data):
    sector=data.get("sector")
    if sector is not None:
        sector=code(data,"sector")
    results=[]
    for row in conn.execute("SELECT code,sector FROM shore_positions ORDER BY sector,code LIMIT 100"):
        if sector is None or row["sector"]==sector:
            results.append(point(conn,row["code"]))
    return {"positions":results}


def current_load(conn,docket,point_key):
    position=point(conn,point_key)
    used=occupied(conn,point_key,docket["starts"],docket["ends"])
    return position["capacity"]-used


def site_plan(conn,data):
    unit=point(conn,code(data,"position"))
    stamp=integer(data,"as_of")
    visits=[dict(row) for row in conn.execute(
        """
        SELECT s.code AS signature,d.code,d.starts,d.ends,d.crowd,d.cloth FROM reshuffle_signatures s
        JOIN stage_dockets d ON d.code=s.docket
        WHERE s.destination=? AND d.state='confirmed' AND d.ends>?
        ORDER BY d.starts,d.code
        """,(unit["code"],stamp),
    )]
    blocks=[dict(row) for row in conn.execute(
        "SELECT code,starts,ends,occupants FROM site_obstructions WHERE position=? AND state='active' AND ends>? ORDER BY starts",
        (unit["code"],stamp),
    )]
    return {"position":unit,"unreleased_performances":visits,"obstructions":blocks,"as_of":stamp}
