import tempfile,time,unittest
from pathlib import Path
from faustus_watch import Watcher,parse
PREFIX="2026/12/05 22:29:13 21101890 cffb06be [INFO Client 5896] "
class WatchTest(unittest.TestCase):
    def test_parser(self):
        self.assertEqual(parse(PREFIX+"Faustus: You've had a sale, exile.")["kind"],"sale")
        self.assertEqual(parse(PREFIX+"Faustus: Sold something while you were gone.")["kind"],"offline")
        self.assertEqual(parse(PREFIX+"Faustus: We've made a trade.")["kind"],"possible")
        self.assertIsNone(parse(PREFIX+"Faustus: I'll let you know."))
        self.assertIsNone(parse(PREFIX+"@From other: Faustus: You've had a sale, exile."))
    def test_tail(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"Client.txt"
            line=PREFIX+"Faustus: You've had a sale, exile.\n"
            p.write_text(line)
            w=Watcher(p);w.start()
            try:
                for _ in range(40):
                    if w.state()["status"]=="watching":break
                    time.sleep(.05)
                self.assertEqual(w.state()["events"],[])
                with p.open("a") as f:f.write(line+line)
                for _ in range(40):
                    if w.state()["events"]:break
                    time.sleep(.05)
                self.assertEqual(len(w.state()["events"]),1)
                self.assertIsNone(w.state()["events"][0]["price"])
            finally:w.stop()
if __name__=="__main__":unittest.main()
