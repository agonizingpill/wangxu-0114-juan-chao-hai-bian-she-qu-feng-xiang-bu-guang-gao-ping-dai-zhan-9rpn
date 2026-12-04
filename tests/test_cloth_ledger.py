from domain import cloth_ledger, shore_map
from domain.seed import CLOTH, FAVORED

from tests.support import ShoreCase


class ClothTest(ShoreCase):
    def test_wrong_material_purpose_holds_an_otherwise_valid_post(self):
        material=cloth_ledger.cloth(self.db,CLOTH)
        arrow=shore_map.point(self.db,"TIDE-ARROW")
        self.assertEqual(cloth_ledger.compatible(material,arrow),"wrong_cloth_purpose")

    def test_condition_must_be_dry_for_live_replacement(self):
        form={"cloth":CLOTH,"reference":"FABRIC-WET","version":1,"rig":"rail",
              "fabric_dry":False,"mount_fit":True,"observed":26000}
        result=cloth_ledger.inspect(self.db,form)
        self.assertEqual(result["cloth"]["state"],"held")
        self.assertFalse(cloth_ledger.cloth_conditions(self.db,{"cloth":CLOTH,"as_of":26300})["eligible"])

    def test_inspection_on_different_rig_is_not_reused(self):
        form={"cloth":CLOTH,"reference":"FABRIC-ALT","version":1,"rig":"stand",
              "fabric_dry":True,"mount_fit":True,"observed":26000}
        self.reject("registered mount",cloth_ledger.inspect,form)

    def test_old_physical_witness_is_stale(self):
        evaluated=cloth_ledger.renewal_queue(self.db,{"as_of":38000})
        self.assertTrue(any(CLOTH==row["cloth"] and "stale" in row["ground_hold"] for row in evaluated["waiting_on_cloth"]))

    def test_recovery_preserves_physical_hold_on_failed_performance(self):
        cloth_ledger.use(self.db,CLOTH,26400)
        self.assertEqual(cloth_ledger.restore(self.db,CLOTH,False)["state"],"held")

    def test_material_configuration_has_a_hard_side_gust_limit(self):
        form={"cloth":"AB-NEW","purpose":"backdrop","rig":"rail","max_gust":8,"max_crosswind":14}
        self.reject("Crosswind ceiling",cloth_ledger.register,form)

    def test_material_agenda_carries_actual_signed_location(self):
        self.docket()
        self.alternatives()
        self.witness()
        self.sign()
        report=cloth_ledger.material_card(self.db,{"cloth":CLOTH,"as_of":26501})
        self.assertEqual(report["mounting_agenda"][0]["destination"],"TIDE-LANE")
        self.assertEqual(report["fit_witnesses"][0]["reference"],"WEAVE-CHECK")
