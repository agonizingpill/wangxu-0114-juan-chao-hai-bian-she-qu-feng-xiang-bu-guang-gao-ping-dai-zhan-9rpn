"""Register time-scoped wind windows and evaluate display orientation conservatively."""
from math import radians, sin

from runtime.errors import BusinessError

from domain.input import code, integer, require_row, transition

HORIZON=7200


def bulletin(conn,key):
    return require_row(conn.execute("SELECT * FROM wind_bulletins WHERE code=?",(key,)).fetchone(),
                       "Wind window bulletin not found")


def reading(data,name):
    value=data.get(name)
    if type(value) not in {float,int} or not 0<=value<=50:
        raise BusinessError(f"{name} must be between zero and fifty",400)
    return float(value)


def add(conn,data):
    key=code(data,"bulletin")
    sector=code(data,"sector")
    if not conn.execute("SELECT 1 FROM shore_positions WHERE sector=?",(sector,)).fetchone():
        raise BusinessError("No active position mapping for this wind sector")
    start,end,observed=(integer(data,field) for field in ("starts","ends","observed"))
    if not observed<=start<end or end-start>21600:
        raise BusinessError("Wind coverage needs an ordered measured interval of at most six hours")
    previous=integer(data,"previous_version")
    before=conn.execute("SELECT COALESCE(MAX(version),0) AS n FROM wind_bulletins WHERE sector=?",
                        (sector,)).fetchone()["n"]
    if before!=previous:
        raise BusinessError("Wind desk bulletin version changed")
    direction=integer(data,"direction",maximum=359)
    gust=reading(data,"gust")
    conn.execute("INSERT INTO wind_bulletins VALUES(?,?,?,?,?,?,?,?)",
                 (key,sector,start,end,observed,direction,gust,previous+1))
    transition(conn,sector,"wind-window-issued",key)
    return bulletin(conn,key)


def select(conn,sector,start,end,as_of):
    row=conn.execute(
        """
        SELECT * FROM wind_bulletins WHERE sector=? AND observed<=? AND starts<? AND ends>?
        ORDER BY version DESC LIMIT 1
        """,(sector,as_of,end,start),
    ).fetchone()
    if row is None:
        return None,"uncovered_wind_window"
    if row["starts"]>start or row["ends"]<end:
        return None,"new_wind_window_only_partially_covers"
    if as_of-row["observed"]>HORIZON:
        return None,"stale_wind_bulletin"
    return dict(row),None


def crosswind(orientation,direction,gust,shelter):
    raw=abs(sin(radians(direction-orientation)))*gust
    return raw*(.72 if shelter=="baffle" else 1.0)


def exposure(current,position,wind):
    lateral=crosswind(position["orientation"],wind["direction"],wind["gust"],position["shelter"])
    if wind["gust"]>current["max_gust"]:
        status="total_gust_exceeds_cloth_limit"
    elif lateral>current["max_crosswind"]:
        status="lateral_gust_exceeds_cloth_limit"
    else:
        status=None
    return {"side_gust":round(lateral,6),"gust":wind["gust"],"direction":wind["direction"],"wind_block":status}


def overview(conn,data):
    sector=code(data,"sector")
    moment=integer(data,"as_of")
    start,end=integer(data,"starts"),integer(data,"ends")
    if end<=start:
        raise BusinessError("Physical display window must have positive duration")
    active,reason=select(conn,sector,start,end,moment)
    return {"sector":sector,"current":active,"hold_reason":reason}


def compare(conn,data):
    first=bulletin(conn,code(data,"older"))
    later=bulletin(conn,code(data,"newer"))
    if first["sector"]!=later["sector"] or later["version"]<=first["version"]:
        raise BusinessError("Compare newer observations from the same physical wind sector")
    turned=abs((later["direction"]-first["direction"]+180)%360-180)
    return {
        "sector":first["sector"],"gust_change":round(later["gust"]-first["gust"],5),
        "heading_turn":turned,"overlap":max(0,min(first["ends"],later["ends"])-max(first["starts"],later["starts"])),
        "prior_version":first["version"],"current_version":later["version"],
    }


def lacking_coverage(conn,data):
    as_of=integer(data,"as_of")
    begin=integer(data,"starts")
    end=integer(data,"ends")
    if begin>=end:
        raise BusinessError("Coverage inspection needs a positive requested window")
    areas=[row["sector"] for row in conn.execute(
        "SELECT DISTINCT sector FROM shore_positions WHERE state='ready' ORDER BY sector",
    )]
    inspected=[]
    for area in areas:
        record,reason=select(conn,area,begin,end,as_of)
        inspected.append({"sector":area,"bulletin":record["code"] if record else None,"reason":reason})
    return {"requested":[begin,end],"checked":inspected}


def difference_card(conn,data):
    from domain.cloth_ledger import cloth
    from domain.shore_map import point
    item=cloth(conn,code(data,"cloth"))
    region=point(conn,code(data,"position"))
    wind=bulletin(conn,code(data,"bulletin"))
    if wind["sector"]!=region["sector"]:
        raise BusinessError("Cloth analysis must use a wind certificate from this position's sector")
    return {"position":region["code"],"cloth":item["code"],"bulletin":wind["code"],
            "side_limit":item["max_crosswind"],"gust_limit":item["max_gust"],
            **exposure(item,region,wind)}


def sector_watch(conn,data):
    key=code(data,"sector")
    as_of=integer(data,"as_of")
    details=[dict(row) for row in conn.execute(
        """
        SELECT code,starts,ends,observed,direction,gust,version FROM wind_bulletins
        WHERE sector=? AND observed<=? ORDER BY observed DESC,version DESC LIMIT 12
        """,(key,as_of),
    )]
    return {
        "sector":key,
        "active_measurements":details,
        "current_gust":details[0]["gust"] if details else None,
        "staleness_seconds":as_of-details[0]["observed"] if details else None,
    }


def absolute_alert(conn,data):
    key=code(data,"bulletin")
    observed=bulletin(conn,key)
    threshold=reading(data,"trigger")
    elevated=observed["gust"]>=threshold
    return {"bulletin":key,"elevated":elevated,"threshold":threshold}
