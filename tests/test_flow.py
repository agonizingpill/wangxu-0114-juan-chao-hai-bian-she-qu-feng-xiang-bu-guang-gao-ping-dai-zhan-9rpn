from concurrent.futures import ThreadPoolExecutor

from domain import position_ranking, stage_handoffs
from domain.seed import FAVORED, TIME, demo, docket_form, witness_form
from runtime.dispatch import invoke
from runtime.errors import BusinessError
from runtime.storage import connect

from tests.support import ShoreCase


class BaysideFlowTest(ShoreCase):
    def test_demo_moves_performance_and_records_actual_condition(self):
        result=demo(self.db)
        self.assertEqual(result["changed"][0]["reason"],"insufficient_capacity")
        self.assertEqual(result["signed"]["destination"],"TIDE-LANE")
        self.assertEqual(result["feedback"]["turnout"],17)

    def test_competing_signatures_cannot_enroll_the_same_cloth_twice(self):
        invoke("open-stage-docket",docket_form(),"operator",self.path)
        payload={"docket":"SHOW-28000","quote":"RACE-OFFER","as_of":TIME,"limit":3}
        invoke("create-reroute-quote",payload,"operator",self.path)
        invoke("attest-stage",witness_form(),"operator",self.path)

        def worker(key):
            try:
                receipt=invoke("sign-reroute",{"signature":key,"quote":"RACE-OFFER","destination":"TIDE-LANE",
                                               "witness":"FIELD-NOTE","as_of":TIME},"admin",self.path)
            except BusinessError as exc:
                return str(exc)
            return receipt["signature"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(worker,("TENT-A","TENT-B")))
        self.assertEqual(sum(answer.startswith("TENT-") for answer in outcomes),1)
        with connect(self.path) as fresh:
            record=stage_handoffs.dossier(fresh,{"docket":"SHOW-28000"})
        self.assertIsNotNone(record["assignment"])

    def test_field_feedback_is_consumed_only_in_future_replay(self):
        self.docket()
        self.alternatives()
        self.witness()
        self.sign()
        feedback={"docket":"SHOW-28000","reference":"AFTER-A","happened":30000,"turnout":18,"retained":True}
        stage_handoffs.close(self.db,feedback)
        early=position_ranking.replay(self.db,{"position":"TIDE-LANE","purpose":"backdrop","as_of":29999})
        next_window=position_ranking.replay(self.db,{"position":"TIDE-LANE","purpose":"backdrop","as_of":32000})
        self.assertEqual(next_window["observations"],early["observations"]+1)

    def test_viewer_cannot_sign_relocation(self):
        with self.assertRaisesRegex(BusinessError,"Role"):
            invoke("sign-reroute",{},"viewer",self.path)

    def test_physical_site_agenda_shrinks_after_confirmed_recovery(self):
        self.docket()
        self.alternatives()
        self.witness()
        self.sign()
        data={"docket":"SHOW-28000","reference":"RACK-RECOVERY","happened":30000,"turnout":18,"retained":True}
        stage_handoffs.close(self.db,data)
        state=stage_handoffs.sightline_status(self.db,{"docket":"SHOW-28000","as_of":30010})
        self.assertFalse(state["active"])
        self.assertEqual(state["blockers"],["no_current_signature"])

    def test_logged_occupancy_persists_beyond_clients_wal_connection(self):
        data={"code":"PERSIST","position":FAVORED,"starts":28000,"ends":30000,"occupants":6}
        invoke("log-occupancy",data,"operator",self.path)
        lookup={"position":FAVORED,"starts":28000,"ends":29999}
        result=invoke("site-capacity",lookup,"viewer",self.path)
        self.assertEqual(result["remaining"],18)
