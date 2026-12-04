from domain import position_ranking, shore_map
from domain.seed import FAVORED, TIME

from tests.support import ShoreCase


class RankingTest(ShoreCase):
    def test_capacity_and_purpose_filter_out_wrong_positions(self):
        self.docket()
        q=self.alternatives()
        self.assertEqual(q["options"][0]["position"],FAVORED)
        self.assertEqual(q["blocked"]["SHELL-CORNER"],"insufficient_capacity")
        self.assertEqual(q["blocked"]["TIDE-ARROW"],"wrong_cloth_purpose")

    def test_offline_replay_trains_only_on_earlier_observations(self):
        profile=position_ranking.replay(self.db,{"position":FAVORED,"purpose":"backdrop","as_of":TIME})
        self.assertEqual(profile["observations"],10)
        self.assertEqual([row["training_rows"] for row in profile["held_out"]],list(range(3,10)))
        self.assertTrue(0<profile["brier"]<1)

    def test_new_live_occupancy_changes_accepted_order(self):
        self.docket()
        self.alternatives()
        shore_map.obstruction(self.db,{"code":"BLOCK","position":FAVORED,"starts":27700,"ends":30000,"occupants":10})
        change=position_ranking.compare_quote(self.db,{"quote":"PROPOSAL","as_of":TIME})
        self.assertFalse(change["current"])
        self.assertEqual(change["removed"],[{"position":FAVORED,"reason":"insufficient_capacity"}])

    def test_withdrawal_removes_old_best_point_immediately(self):
        self.docket()
        self.alternatives()
        shore_map.set_state(self.db,{"position":FAVORED,"state":"withdrawn","version":1})
        updated=self.alternatives("FRESH")
        self.assertEqual(updated["blocked"][FAVORED],"position_withdrawn")

    def test_empirical_fit_near_gust_outranks_irrelevant_support(self):
        example=[{"gust":8,"seen_at":20000,"retained":1},{"gust":25,"seen_at":24900,"retained":0}]
        kept,_=position_ranking.agreement(example,8,25000)
        declined,_=position_ranking.agreement(example,25,25000)
        self.assertGreater(kept,declined)

    def test_strong_new_sidewind_filters_another_candidate(self):
        self.docket()
        self.forecast(gust=13,direction=5)
        q=self.alternatives()
        self.assertEqual(q["blocked"]["TIDE-LANE"],"lateral_gust_exceeds_cloth_limit")
