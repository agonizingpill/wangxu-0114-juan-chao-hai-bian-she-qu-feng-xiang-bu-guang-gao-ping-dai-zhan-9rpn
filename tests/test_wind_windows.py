from domain import wind_windows
from domain.seed import CLOTH

from tests.support import ShoreCase


class WindTest(ShoreCase):
    def test_partial_latest_window_does_not_borrow_older_coverage(self):
        self.forecast(ends=28800)
        report=wind_windows.overview(self.db,{"sector":"EAST-QUAY","as_of":26400,"starts":28000,"ends":30000})
        self.assertEqual(report["hold_reason"],"new_wind_window_only_partially_covers")

    def test_forecast_that_happened_after_read_is_not_used(self):
        self.forecast(observed=26900)
        old,reason=wind_windows.select(self.db,"EAST-QUAY",28000,30000,26500)
        self.assertEqual(old["code"],"WX-E1")
        self.assertIsNone(reason)

    def test_crosswind_varies_by_exact_mount(self):
        perpendicular=wind_windows.crosswind(90,0,10,"open")
        shielded=wind_windows.crosswind(90,0,10,"baffle")
        parallel=wind_windows.crosswind(90,90,10,"open")
        self.assertAlmostEqual(perpendicular,10)
        self.assertAlmostEqual(shielded,7.2)
        self.assertAlmostEqual(parallel,0)

    def test_sector_boundaries_block_foreign_proof(self):
        data={"cloth":CLOTH,"position":"TIDE-LANE","bulletin":"WX-W1"}
        self.reject("position's sector",wind_windows.difference_card,data)

    def test_invalid_input_cannot_record_negative_physical_gust(self):
        form={"bulletin":"WX-NEG","sector":"EAST-QUAY","starts":27000,"ends":33000,
              "observed":26200,"direction":0,"gust":-1,"previous_version":1}
        self.reject("between",wind_windows.add,form)

    def test_wind_watch_does_not_expose_unreleased_latest_cell(self):
        self.forecast()
        timeline=wind_windows.sector_watch(self.db,{"sector":"EAST-QUAY","as_of":26180})
        self.assertEqual(len(timeline["active_measurements"]),1)
        self.assertEqual(timeline["active_measurements"][0]["code"],"WX-E1")
