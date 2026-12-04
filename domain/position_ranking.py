"""Score remaining wind-cloth display positions with sliding empirical evidence."""
from hashlib import sha256
import json

from runtime.dispatch import canonical
from runtime.errors import BusinessError

from domain import cloth_ledger, mount_frames, shore_map, wind_windows
from domain.input import boolean, choice, code, integer, require_row


def docket(conn,key):
    return require_row(conn.execute("SELECT * FROM stage_dockets WHERE code=?",(key,)).fetchone(),
                       "Wind-cloth performance docket not found")


def historical(conn,place,purpose,as_of):
    return [dict(row) for row in conn.execute(
        """
        SELECT event_ref,seen_at,gust,retained FROM stage_observations
        WHERE position=? AND purpose=? AND seen_at<? AND seen_at>=?
        ORDER BY seen_at DESC,event_ref LIMIT 16
        """,(place,purpose,as_of,max(0,as_of-120000)),
    )]


def add_observation(conn,data):
    unit=shore_map.point(conn,code(data,"position"))
    claimed=choice(data,"purpose",shore_map.PURPOSES)
    if claimed not in unit["uses"]:
        raise BusinessError("Archived sign must be for a permitted purpose at this location")
    values=(code(data,"reference"),unit["code"],claimed,integer(data,"seen_at"),
             wind_windows.reading(data,"gust"),boolean(data,"retained"))
    conn.execute("INSERT INTO stage_observations VALUES(?,?,?,?,?,?)",values)
    return {"reference":values[0],"retained":values[-1]}


def agreement(samples,gust,as_of):
    weighted=0.0
    kept=0.0
    for row in samples:
        recent=1/(1+max(0,as_of-row["seen_at"])/5000)
        matching=1/(1+abs(row["gust"]-gust)/3)
        evidence=recent*matching
        weighted+=evidence
        kept+=evidence*row["retained"]
    chance=(1+kept)/(2+weighted)
    return chance,weighted


def candidates(conn,showing,as_of):
    if showing["state"]!="waiting" or as_of>=showing["starts"]:
        raise BusinessError("Select display alternatives while a performance is waiting and upcoming")
    cloth=cloth_ledger.cloth(conn,showing["cloth"])
    stamp=cloth_ledger.clearance(conn,cloth,as_of)
    accepted=[]
    blocked={}
    identity=[]
    for item in shore_map.public_map(conn,{})["positions"]:
        place=item["code"]
        remaining=shore_map.current_load(conn,showing,place)
        wind,restriction=wind_windows.select(conn,item["sector"],showing["starts"],showing["ends"],as_of)
        movement=cloth_ledger.compatible(cloth,item)
        if item["state"]!="ready":
            restriction="position_"+item["state"]
        elif remaining<showing["crowd"]:
            restriction="insufficient_capacity"
        elif movement:
            restriction=movement
        if restriction:
            blocked[place]=restriction
            identity.append((place,item["version"],remaining,wind["code"] if wind else None,restriction))
            continue
        risk=wind_windows.exposure(cloth,item,wind)
        if risk["wind_block"]:
            blocked[place]=risk["wind_block"]
            identity.append((place,item["version"],remaining,wind["code"],risk["wind_block"]))
            continue
        frame_block=mount_frames.position_block(conn,cloth["code"],item,wind["gust"])
        if frame_block:
            blocked[place]=frame_block
            identity.append((place,item["version"],remaining,wind["code"],frame_block))
            continue
        records=historical(conn,place,cloth["purpose"],as_of)
        chance,evidence=agreement(records,wind["gust"],as_of)
        local=.10 if showing["origin_sector"]==item["sector"] else 0
        capacity=1-(remaining-showing["crowd"])/item["capacity"]
        margin=(cloth["max_crosswind"]-risk["side_gust"])/cloth["max_crosswind"]
        score=.55*chance+.17*capacity+.18*margin+local
        accepted.append({
            "position":place,"sector":item["sector"],"bulletin":wind["code"],"remaining":remaining,
            "estimated_retention":round(chance,6),"effective_observations":round(evidence,5),
            "side_gust":risk["side_gust"],"gust":wind["gust"],"score":round(score,7),
        })
        identity.append((place,item["version"],remaining,wind["code"],records))
    checksum=sha256(canonical({"cloth_version":cloth["version"],"check":stamp["reference"],
                               "mounts":mount_frames.mount_evidence_digest(conn),"basis":identity}).encode()).hexdigest()
    return accepted,blocked,checksum


def reflow(conn,data):
    identifier=code(data,"quote")
    showing=docket(conn,code(data,"docket"))
    as_of=integer(data,"as_of")
    limit=integer(data,"limit",minimum=1,maximum=15)
    accepted,blocked,stamp=candidates(conn,showing,as_of)
    ranked=sorted(accepted,key=lambda item:(-item["score"],item["position"]))[:limit]
    result={"quote":identifier,"docket":showing["code"],"as_of":as_of,"options":ranked,"blocked":blocked,"snapshot":stamp}
    conn.execute("INSERT INTO reroute_quotes VALUES(?,?,?,?,?,?)",
                 (identifier,showing["code"],as_of,limit,stamp,canonical(result)))
    return result


def quote(conn,key):
    row=require_row(conn.execute("SELECT * FROM reroute_quotes WHERE code=?",(key,)).fetchone(),
                    "Performance reroute quote not found")
    return json.loads(row["quote_json"])


def compare_quote(conn,data):
    initial=quote(conn,code(data,"quote"))
    current=docket(conn,initial["docket"])
    now=integer(data,"as_of")
    try:
        available,blocked,stamp=candidates(conn,current,now)
    except BusinessError:
        # A late mount record can hold the cloth after its quote was prepared.
        # The quote is still stale; report it without a usable shortlist.
        return {"quote":initial["quote"],"current":False,"added":[],
                "removed":[{"position":entry["position"],"reason":"cloth_conditions_changed"}
                           for entry in initial["options"]]}
    offered={entry["position"] for entry in initial["options"]}
    current_places={entry["position"] for entry in available}
    return {"quote":initial["quote"],"current":stamp==initial["snapshot"],"added":sorted(current_places-offered),
            "removed":[{"position":place,"reason":blocked[place]} for place in sorted(offered-current_places)]}


def replay(conn,data):
    place=shore_map.point(conn,code(data,"position"))
    scope=choice(data,"purpose",shore_map.PURPOSES)
    end=integer(data,"as_of")
    if scope not in place["uses"]:
        raise BusinessError("Replay must use observations from a supported display purpose")
    sample=list(reversed(historical(conn,place["code"],scope,end)))
    scored=[]
    for actual in sample:
        before=[row for row in sample if row["seen_at"]<actual["seen_at"]]
        if len(before)<3:
            continue
        predicted,support=agreement(before,actual["gust"],actual["seen_at"])
        scored.append({"reference":actual["event_ref"],"predicted":round(predicted,7),
                       "retained":int(actual["retained"]),"training_rows":len(before),
                       "weight":round(support,5),"at":actual["seen_at"]})
    brier=sum((entry["predicted"]-entry["retained"])**2 for entry in scored)/len(scored) if scored else None
    return {"position":place["code"],"purpose":scope,"observations":len(sample),
            "held_out":scored,"brier":round(brier,7) if brier is not None else None}
