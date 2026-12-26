import unittest
from datetime import date
from scripts.kurum_scan import pilot_rows,scheduled_rows,validate,run

def row(code,agent,kind="sube"):
    return {"unit_code":code,"unit_name":code,"unit_kind":kind,"agent_code":agent,
        "source_url":"https://www.ibb.istanbul/"+code,"roster_url":"https://www.ibb.istanbul/organizasyon"}
class Tests(unittest.TestCase):
    def test_pilot_one_each(self):
        rows=[row("a","DB-001"),row("b","DB-001","daire"),row("c","DB-002")]
        self.assertEqual({x["unit_code"] for x in pilot_rows(rows)},{"b","c"})
    def test_rotation_complete(self):
        rows=[row(str(i),"DB-001") for i in range(167)]
        from datetime import timedelta
        days=[date(2026,1,1)+timedelta(days=i) for i in range(34)]
        groups=[scheduled_rows(rows,d) for d in days]
        self.assertTrue(all(len(g)<=5 for g in groups))
        self.assertEqual({r["unit_code"] for g in groups for r in g},{r["unit_code"] for r in rows})
    def test_reject_unapproved(self):
        bad=row("a","DB-001")
        bad["source_url"]="https://other.istanbul/a"
        with self.assertRaises(ValueError): validate([bad])
    def test_reject_duplicate(self):
        a=row("a","DB-001")
        with self.assertRaises(ValueError): validate([a,a])
    def test_failed_source_does_not_stop(self):
        class Fake:
            def call(self,*args,**kw): return [row("a","DB-001"),row("b","DB-002")]
        seen=[]
        def fetch(url):
            seen.append(url)
            raise ValueError("test")
        self.assertEqual(run(Fake(),"pilot",fetch,lambda _:None),2)
        self.assertEqual(len(seen),2)
