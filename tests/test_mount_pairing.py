from domain import cloth_ledger, mount_frames, position_ranking, stage_handoffs, wind_windows
from domain.seed import CLOTH, FRAME, SPARE, TIME, seed
from runtime.storage import connect

from tests.support import ShoreCase


class MountedPairingTest(ShoreCase):
    def setUp(self):
        super().setUp()
        # An earlier quay bulletin so a field record can cite its own weather.
        wind_windows.add(self.db,{"bulletin":"WX-E0","sector":"EAST-QUAY","starts":24000,"ends":27000,
                                  "observed":24000,"direction":80,"gust":8,"previous_version":1})
        self.docket()
        self.alternatives()
        self.witness()

    def slip(self,reference="SLIP-A",frame=FRAME,outcome="slack",observed=26200,cloth=CLOTH,
             position="TIDE-LANE",gust=8,source="late_field"):
        return mount_frames.record(self.db,{"reference":reference,"cloth":cloth,"frame":frame,
                                            "position":position,"bulletin":"WX-E0","observed":observed,
                                            "gust":gust,"outcome":outcome,"source":source})

    def recheck(self,observed=26300,frame=FRAME):
        return mount_frames.inspect(self.db,{"frame":frame,
            "version":mount_frames.frame(self.db,frame)["version"],"rig":"rail",
            "mount_fit":True,"observed":observed,"reference":f"RECHECK-{frame}-{observed}"})

    def reweigh(self,observed=26300,cloth=CLOTH):
        return cloth_ledger.inspect(self.db,{"cloth":cloth,
            "version":cloth_ledger.cloth(self.db,cloth)["version"],"rig":"rail",
            "fabric_dry":True,"mount_fit":True,"observed":observed,"reference":f"CLOTH-{cloth}-{observed}"})

    def test_slip_opens_recheck_entry_naming_evidence_order(self):
        # The cloth held elsewhere at the same gust; the frame did not.
        self.slip("CLOTH-HELD",frame=SPARE,outcome="normal",observed=25600)
        self.slip()
        queue=mount_frames.recheck_queue(self.db,{"as_of":TIME})
        entry=queue["recheck"][0]
        self.assertEqual((entry["cloth"],entry["frame"]),(CLOTH,FRAME))
        self.assertEqual(entry["inspect_first"],"frame")
        self.assertEqual(entry["still_needs"],["cloth","frame"])
        self.assertIn("similar gust",entry["ground"])

    def test_suspected_frame_is_withheld_not_lent_again(self):
        self.slip()
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"held")
        self.assertEqual(cloth_ledger.cloth(self.db,CLOTH)["state"],"held")
        # Re-weighing the cloth alone does not release the suspect frame.
        self.reweigh()
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"held")
        # The point stays usable only on another frame, and only with a fresh quote.
        quote=position_ranking.reflow(self.db,{"quote":"SPARE","docket":"SHOW-28000","as_of":TIME,"limit":5})
        self.assertIn("TIDE-LANE",{entry["position"] for entry in quote["options"]})
        signed=stage_handoffs.sign(self.db,{"signature":"ELSEWHERE","quote":"SPARE","destination":"TIDE-LANE",
                                            "as_of":TIME,"witness":"FIELD-NOTE"})
        self.assertEqual(signed["frame"],SPARE)

    def test_pairing_unseals_only_after_both_cloth_and_frame_recheck(self):
        self.slip()
        self.recheck()
        self.assertEqual(mount_frames.recheck_queue(self.db,{"as_of":TIME})["recheck"][0]["still_needs"],["cloth"])
        self.reweigh()
        self.assertEqual(mount_frames.recheck_queue(self.db,{"as_of":TIME})["recheck"],[])
        current=position_ranking.reflow(self.db,{"quote":"AFTER","docket":"SHOW-28000","as_of":TIME,"limit":5})
        self.assertIn("TIDE-LANE",{entry["position"] for entry in current["options"]})
        signed=stage_handoffs.sign(self.db,{"signature":"RECOVERED","quote":"AFTER","destination":"TIDE-LANE",
                                            "as_of":TIME,"witness":"FIELD-NOTE"})
        self.assertEqual(signed["frame"],FRAME)

    def test_rechecking_one_side_leaves_the_other_held(self):
        self.slip()
        self.reweigh()
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"held")
        self.assertEqual(mount_frames.recheck_queue(self.db,{"as_of":TIME})["recheck"][0]["still_needs"],["frame"])

    def test_frame_only_recheck_does_not_unseal_the_pairing(self):
        self.slip()
        # Passing the shop check while the cloth side is still unreviewed keeps
        # the frame held; only the cloth re-check releases it.
        self.recheck()
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"held")
        self.assertEqual(mount_frames.released(self.db,FRAME),(False,"frame_recheck_pending"))
        self.reweigh()
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"held")  # cache left stale on purpose
        self.assertEqual(mount_frames.released(self.db,FRAME),(True,None))
        self.assertEqual(mount_frames.recheck_queue(self.db,{"as_of":TIME})["recheck"],[])

    def test_untried_pairing_signs_on_circumstantial_evidence(self):
        # HARBOR-01 held on the spare frame at a similar gust; RACK-A is clean.
        self.slip("SPARE-HELD",frame=SPARE,outcome="normal",observed=26000)
        current=position_ranking.reflow(self.db,{"quote":"SPARED","docket":"SHOW-28000","as_of":TIME,"limit":5})
        signed=stage_handoffs.sign(self.db,{"signature":"UNTRIED","quote":"SPARED","destination":"TIDE-LANE",
                                            "as_of":TIME,"witness":"FIELD-NOTE","frame":SPARE})
        self.assertEqual(signed["frame"],SPARE)

    def test_swapping_cloth_does_not_clear_a_failed_frame(self):
        self.slip()
        self.reweigh()
        self.recheck()
        # Frame passes the shop check and the existing pairing is released.
        self.assertEqual(mount_frames.recheck_queue(self.db,{"as_of":TIME})["recheck"],[])
        fresh=position_ranking.reflow(self.db,{"quote":"SAME-TRY","docket":"SHOW-28000","as_of":TIME,"limit":5})
        signed=stage_handoffs.sign(self.db,{"signature":"SAME","quote":"SAME-TRY","destination":"TIDE-LANE",
                                            "as_of":TIME,"witness":"FIELD-NOTE","frame":FRAME})
        self.assertEqual(signed["frame"],FRAME)
        # A later slip takes the borrowed frame out of service again.
        self.slip("OTHER-CLOTH",outcome="slack",observed=26350)
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"held")

    def test_late_field_slip_invalidates_prepared_quote(self):
        later=position_ranking.reflow(self.db,{"quote":"PREPARED","docket":"SHOW-28000","as_of":TIME,"limit":5})
        self.assertTrue(later["options"])
        self.slip("LATE",observed=26400)
        monitor=position_ranking.compare_quote(self.db,{"quote":"PREPARED","as_of":TIME})
        self.assertFalse(monitor["current"])
        self.assertEqual({row["reason"] for row in monitor["removed"]},{"cloth_conditions_changed"})
        self.reject("changed",stage_handoffs.sign,
                    {"signature":"STALE","quote":"PREPARED","destination":"TIDE-LANE","as_of":TIME,"witness":"FIELD-NOTE"})

    def test_recheck_clears_only_the_frame_actually_inspected(self):
        self.slip()
        self.reweigh()
        self.recheck(frame=FRAME)
        # The other frame never slipped; it still needs no shop visit.
        self.assertEqual(mount_frames.frame(self.db,SPARE)["state"],"available")
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"available")
        current=position_ranking.reflow(self.db,{"quote":"ONE","docket":"SHOW-28000","as_of":TIME,"limit":5})
        self.assertIn("TIDE-LANE",{entry["position"] for entry in current["options"]})

    def test_performance_mount_records_the_pairing_it_actually_used(self):
        self.reweigh()
        self.recheck()
        fresh=position_ranking.reflow(self.db,{"quote":"TWO","docket":"SHOW-28000","as_of":TIME,"limit":5})
        signed=stage_handoffs.sign(self.db,{"signature":"STAGE-APPROVED","quote":"TWO","destination":"TIDE-LANE",
                                            "as_of":TIME,"witness":"FIELD-NOTE"})
        self.assertEqual(signed["frame"],FRAME)
        closed=stage_handoffs.close(self.db,{"docket":"SHOW-28000","reference":"HELD-UP","happened":30000,
                                             "turnout":18,"retained":True})
        self.assertEqual(closed["condition"],"stored")
        self.assertIsNone(mount_frames.last_slack(self.db,FRAME))
        record=self.db.execute("SELECT * FROM mount_records WHERE docket='SHOW-28000'").fetchone()
        self.assertEqual(record["outcome"],"normal")
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"available")

    def test_failed_frame_condition_is_kept_after_collection(self):
        self.reweigh()
        self.recheck()
        fresh=position_ranking.reflow(self.db,{"quote":"THREE","docket":"SHOW-28000","as_of":TIME,"limit":5})
        stage_handoffs.sign(self.db,{"signature":"WET","quote":"THREE","destination":"TIDE-LANE",
                                     "as_of":TIME,"witness":"FIELD-NOTE"})
        stage_handoffs.close(self.db,{"docket":"SHOW-28000","reference":"LOOSE","happened":30000,
                                      "turnout":18,"retained":True,"mount_outcome":"slack"})
        self.assertEqual(mount_frames.frame(self.db,FRAME)["state"],"held")
        queue=mount_frames.recheck_queue(self.db,{"as_of":30010})
        self.assertEqual(queue["recheck"][0]["inspect_first"],"both")
