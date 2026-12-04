"""Persistent isolated facility fixtures for the shore performance desk."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from domain import position_ranking, stage_handoffs, wind_windows
from domain.seed import FAVORED, TIME, docket_form, seed, witness_form
from runtime.errors import BusinessError
from runtime.storage import connect


class ShoreCase(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"shore.sqlite"
        self.db=connect(self.path)
        self.addCleanup(self.db.close)
        seed(self.db)
        self.db.commit()

    def reject(self,error,action,data):
        with self.assertRaisesRegex(BusinessError,error):
            action(self.db,data)

    def docket(self,name="SHOW-28000",crowd=18):
        return stage_handoffs.open_docket(self.db,docket_form(name,crowd))

    def alternatives(self,name="PROPOSAL",docket="SHOW-28000",now=TIME):
        return position_ranking.reflow(self.db,{"quote":name,"docket":docket,"as_of":now,"limit":5})

    def witness(self,**changes):
        return stage_handoffs.attest(self.db,{**witness_form(),**changes})

    def sign(self,name="STAGE-APPROVED",dest="TIDE-LANE",paper="FIELD-NOTE",quote="PROPOSAL"):
        return stage_handoffs.sign(self.db,{"signature":name,"quote":quote,"destination":dest,"as_of":TIME,"witness":paper})

    def forecast(self,**changes):
        update={"bulletin":"WX-E2","sector":"EAST-QUAY","starts":27000,"ends":33000,
                "observed":26200,"direction":0,"gust":9,"previous_version":1}
        return wind_windows.add(self.db,{**update,**changes})
