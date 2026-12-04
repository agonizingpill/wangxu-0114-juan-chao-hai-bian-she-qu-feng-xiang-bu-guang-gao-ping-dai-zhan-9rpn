from domain import cloth_ledger, position_ranking, shore_map, stage_handoffs, wind_windows
from domain.seed import CLOTH, FAVORED, TIME, witness_form
from runtime.dispatch import invoke

from tests.support import ShoreCase


class LiveRecoveryTest(ShoreCase):
    def test_new_wind_window_ignores_old_recommendation_despite_same_gust(self):
        self.docket()
        self.alternatives()
        self.witness()
        self.forecast(direction=90)
        monitor=position_ranking.compare_quote(self.db,{"quote":"PROPOSAL","as_of":TIME})
        self.assertFalse(monitor["current"])
        self.assertEqual(monitor["removed"],[])
        self.reject("recompute",stage_handoffs.sign,{"signature":"FIRST","quote":"PROPOSAL","as_of":TIME,
                    "destination":"TIDE-LANE","witness":"FIELD-NOTE"})

    def test_making_fresh_forecast_requires_same_departure_snapshot(self):
        self.docket()
        previous=self.alternatives()
        revise=self.forecast(direction=92)
        newest=self.alternatives("FRESH")
        self.assertNotEqual(previous["snapshot"],newest["snapshot"])
        self.assertEqual(next(row for row in newest["options"] if row["position"]=="TIDE-LANE")["bulletin"],
                         revise["code"])
        sheet={**witness_form(),"bulletin":"WX-E2","witness":"FRESH-PAPER"}
        stage_handoffs.attest(self.db,sheet)
        output=self.sign(quote="FRESH",paper="FRESH-PAPER")
        self.assertEqual(output["destination"],"TIDE-LANE")

    def test_second_pass_cannot_consume_cloth_already_mounted_for_first(self):
        self.docket()
        self.docket("SHOW-SECOND")
        self.alternatives()
        self.witness()
        self.sign()
        self.reject("currently dry",position_ranking.reflow,
                    {"quote":"MOUNTED-OFFER","docket":"SHOW-SECOND","as_of":TIME,"limit":6})
        self.assertEqual(cloth_ledger.latest_witness(self.db,{"cloth":CLOTH})["state"],"mounted")

    def test_dynamic_site_capacity_does_not_cache_old_physical_count(self):
        query={"position":FAVORED,"starts":28000,"ends":30000}
        before=invoke("site-capacity",query,"viewer",self.path,"cap-read")
        invoke("log-occupancy",{"position":FAVORED,"code":"DYNAMIC","starts":28100,"ends":28500,
                                "occupants":10},"operator",self.path)
        after=invoke("site-capacity",query,"viewer",self.path,"cap-read")
        self.assertEqual((before["remaining"],after["remaining"]),(24,14))

    def test_fixed_clock_observations_contribute_no_future_information(self):
        higher=wind_windows.sector_watch(self.db,{"sector":"EAST-QUAY","as_of":26100})
        self.forecast(gust=14,observed=26800)
        lower=wind_windows.sector_watch(self.db,{"sector":"EAST-QUAY","as_of":26100})
        self.assertEqual(higher,lower)
        alert=wind_windows.absolute_alert(self.db,{"bulletin":"WX-E2","trigger":12})
        self.assertTrue(alert["elevated"])

    def test_withdrawn_point_suppresses_live_placement_without_hiding_signature(self):
        self.docket()
        self.alternatives()
        self.witness()
        signed=self.sign()
        shore_map.set_state(self.db,{"position":"TIDE-LANE","version":1,"state":"withdrawn"})
        current=stage_handoffs.sightline_status(self.db,{"docket":"SHOW-28000","as_of":TIME})
        self.assertIn("position_withdrawn",current["blockers"])
        evidence=stage_handoffs.dossier(self.db,{"docket":"SHOW-28000"})
        self.assertEqual(evidence["assignment"]["code"],signed["signature"])

    def test_cloth_partial_natural_wind_replays_keep_known_actual_outcomes(self):
        self.docket()
        self.alternatives()
        self.witness()
        self.sign()
        roll={"docket":"SHOW-28000","reference":"NIGHT-RECORD","turnout":13,"retained":False,"happened":30500}
        stage_handoffs.close(self.db,roll)
        report=position_ranking.replay(self.db,{"position":"TIDE-LANE","purpose":"backdrop","as_of":31000})
        learned=report["held_out"][-1]
        self.assertEqual(learned["reference"],"EDGE-NIGHT-RECORD")
        self.assertEqual(learned["retained"],0)
