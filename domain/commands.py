"""Expose physical placement, wind clearance, replay and fallback routing actions."""
from domain import cloth_ledger, mount_frames, position_ranking, shore_map, stage_handoffs, wind_windows

ALL=("admin","operator","viewer")
STAFF=("admin","operator")
ADMIN=("admin",)


def wrap(target,roles):
    def handler(conn,body,_role):
        return target(conn,body)
    return handler,roles


OPERATIONS={
    "shore-map":wrap(shore_map.public_map,ALL),"create-position":wrap(shore_map.create,ADMIN),
    "set-position-state":wrap(shore_map.set_state,ADMIN),"log-occupancy":wrap(shore_map.obstruction,STAFF),
    "clear-occupancy":wrap(shore_map.clear,STAFF),"site-capacity":wrap(shore_map.seats,ALL),"site-agenda":wrap(shore_map.site_plan,STAFF),
    "cloth-stock":wrap(cloth_ledger.inventory,ALL),"register-cloth":wrap(cloth_ledger.register,ADMIN),
    "inspect-cloth":wrap(cloth_ledger.inspect,STAFF),"cloth-conditions":wrap(cloth_ledger.cloth_conditions,STAFF),
    "cloth-renewals":wrap(cloth_ledger.renewal_queue,STAFF),"material-card":wrap(cloth_ledger.material_card,STAFF),
    "new-wind-window":wrap(wind_windows.add,STAFF),"wind-window":wrap(wind_windows.overview,ALL),
    "compare-wind":wrap(wind_windows.compare,STAFF),"wind-coverage":wrap(wind_windows.lacking_coverage,STAFF),
    "wind-watch":wrap(wind_windows.sector_watch,STAFF),"wind-alert":wrap(wind_windows.absolute_alert,STAFF),"cloth-witness":wrap(cloth_ledger.latest_witness,STAFF),"cloth-exposure":wrap(wind_windows.difference_card,STAFF),
    "open-stage-docket":wrap(stage_handoffs.open_docket,STAFF),"attest-stage":wrap(stage_handoffs.attest,STAFF),
    "create-reroute-quote":wrap(position_ranking.reflow,STAFF),"compare-quote":wrap(position_ranking.compare_quote,STAFF),
    "log-earlier-performance":wrap(position_ranking.add_observation,ADMIN),"replay-position":wrap(position_ranking.replay,STAFF),
    "sign-reroute":wrap(stage_handoffs.sign,ADMIN),"record-performance":wrap(stage_handoffs.close,STAFF),
    "stage-docket":wrap(stage_handoffs.dossier,ALL),"cancel-waiting-stage":wrap(stage_handoffs.revoke_waiting,ADMIN),
    "inspect-live-signature":wrap(stage_handoffs.sightline_status,STAFF),
    "register-frame":wrap(mount_frames.register,ADMIN),"frame-stock":wrap(mount_frames.stock,ALL),
    "inspect-frame":wrap(mount_frames.inspect,STAFF),"record-mount":wrap(mount_frames.record,STAFF),
    "mount-recheck":wrap(mount_frames.recheck_queue,STAFF),
}
NO_REPLAY=frozenset({
    "shore-map","site-capacity","site-agenda","cloth-stock","cloth-conditions","cloth-renewals","material-card",
    "cloth-witness","wind-alert","wind-window","compare-wind","wind-coverage","wind-watch","cloth-exposure","compare-quote","replay-position",
    "stage-docket","inspect-live-signature","frame-stock","mount-recheck",
})
