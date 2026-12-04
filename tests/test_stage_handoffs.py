from domain import cloth_ledger, shore_map, stage_handoffs
from domain.seed import CLOTH, FAVORED, TIME, witness_form
from runtime.errors import BusinessError

from tests.support import ShoreCase


class FieldDeskTest(ShoreCase):
    def setUp(self):
        super().setUp()
        self.docket()
        self.alternatives()

    def test_witness_must_have_current_bulletin(self):
        self.forecast()
        self.reject("actual wind",stage_handoffs.attest,witness_form())

    def test_wrong_physical_point_cannot_sign(self):
        self.witness()
        with self.assertRaisesRegex(BusinessError,"field witness"):
            self.sign(dest=FAVORED)

    def test_occupancy_invalidates_signed_shortlist_before_issue(self):
        self.witness()
        shore_map.obstruction(self.db,{"code":"SITE-OVER","position":FAVORED,"starts":28000,"ends":31000,"occupants":13})
        with self.assertRaisesRegex(BusinessError,"recompute"):
            self.sign()

    def test_closed_or_expired_witness_remains_stored_for_audit(self):
        proof=self.witness(verified_available=False)
        self.assertFalse(proof["verified_available"])
        with self.assertRaisesRegex(BusinessError,"available position"):
            self.sign()

    def test_real_feedback_updates_cloth_to_held(self):
        self.witness()
        self.sign()
        close={"docket":"SHOW-28000","reference":"WET-NOTE","happened":30000,"turnout":13,"retained":False}
        result=stage_handoffs.close(self.db,close)
        self.assertEqual(result["condition"],"held")
        self.assertEqual(cloth_ledger.cloth(self.db,CLOTH)["state"],"held")

    def test_late_wind_change_blocks_previously_signed_live_plan(self):
        self.witness()
        self.sign()
        self.forecast(gust=14,direction=5)
        latest=stage_handoffs.sightline_status(self.db,{"docket":"SHOW-28000","as_of":TIME})
        self.assertFalse(latest["active"])
        self.assertIn("lateral_gust_exceeds_cloth_limit",latest["blockers"])

    def test_cancelled_waiting_docket_never_becomes_public_stage(self):
        stage_handoffs.revoke_waiting(self.db,{"docket":"SHOW-28000","reference":"CANCEL-01"})
        self.assertEqual(stage_handoffs.dossier(self.db,{"docket":"SHOW-28000"})["docket"]["state"],"cancelled")
        with self.assertRaisesRegex(BusinessError,"waiting"):
            self.witness()
