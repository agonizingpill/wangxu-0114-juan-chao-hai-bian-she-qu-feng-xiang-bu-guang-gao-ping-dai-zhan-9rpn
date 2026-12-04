from domain import shore_map
from domain.seed import FAVORED

from tests.support import ShoreCase


class GroundTest(ShoreCase):
    def test_physical_support_has_mount_and_use(self):
        position=shore_map.point(self.db,FAVORED)
        self.assertEqual(position["uses"],["backdrop"])
        self.assertEqual(position["rigs"],["rail"])
        self.assertEqual(position["capacity"],24)

    def test_retired_display_cannot_reopen(self):
        shore_map.set_state(self.db,{"position":FAVORED,"state":"withdrawn","version":1})
        self.reject("permanently",shore_map.set_state,{"position":FAVORED,"state":"ready","version":2})

    def test_overlapping_block_uses_cumulative_peak(self):
        shore_map.obstruction(self.db,{"code":"VOL-A","position":FAVORED,"starts":28000,"ends":28400,"occupants":10})
        shore_map.obstruction(self.db,{"code":"VOL-B","position":FAVORED,"starts":28400,"ends":28800,"occupants":11})
        used=shore_map.seats(self.db,{"position":FAVORED,"starts":28000,"ends":28800})
        self.assertEqual(used["used"],11)
        self.assertEqual(used["remaining"],13)

    def test_active_performance_blocks_too_many_additional_people(self):
        self.docket()
        self.alternatives()
        self.witness()
        self.sign()
        restricted={"position":"TIDE-LANE","code":"CREW-OVER","starts":28100,"ends":28900,"occupants":15}
        self.reject("exceed",shore_map.obstruction,restricted)

    def test_obstruction_clearing_is_not_backdated(self):
        shore_map.obstruction(self.db,{"position":FAVORED,"code":"BLOCK-A","starts":28000,"ends":29000,"occupants":6})
        self.reject("already started",shore_map.clear,{"code":"BLOCK-A","as_of":27999})
        shore_map.clear(self.db,{"code":"BLOCK-A","as_of":28001})
        self.assertEqual(shore_map.occupied(self.db,FAVORED,28000,29000),0)

    def test_position_state_rejects_call_with_stale_ledger_version(self):
        shore_map.set_state(self.db,{"position":FAVORED,"state":"held","version":1})
        self.reject("revision changed",shore_map.set_state,{"position":FAVORED,"state":"ready","version":1})
