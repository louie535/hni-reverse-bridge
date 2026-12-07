import sys
import types
import unittest
from pathlib import Path
cfg = types.ModuleType("config")
cfg.CHANNEL = 1
cfg.CHANNEL_NAME = "ExampleChannel"
cfg.BLOCK_NAMES = ("TEST1", "TEST-GATEWAY")
cfg.DATA = Path("/tmp")
sys.modules["config"] = cfg
import meshcore_bridge as bridge

def payload(text="EXAMPLE: Hello Mesh", channel=1, stamp=1771450057, txt_type=0):
    return {"type":"CHAN", "channel_idx":channel, "txt_type":txt_type,
            "sender_timestamp":stamp, "text":text}

class Tests(unittest.TestCase):
    def test_chat(self):
        key, text = bridge.eligible_chat(payload())
        self.assertEqual(text, "[MC:EXAMPLE] Hello Mesh")
        self.assertEqual(key, bridge.eligible_chat(payload())[0])
        self.assertNotEqual(key, bridge.eligible_chat(payload(stamp=1771450058))[0])
    def test_loop(self):
        for text in ("EXAMPLE: [MT:Test] Hello", "EXAMPLE: [MC:Test] Hello", "EXAMPLE: [1/2] [MT:Test] Hello"):
            self.assertIsNone(bridge.eligible_chat(payload(text)))
    def test_gateway(self):
        for text in ("TEST-GATEWAY: [2/2] gusts up to 50 mph", "TEST-GATEWAY: HNI WX Example City",
                     "TEST1: gateway activated", "TEST-GATEWAY: [MT:EXAMPLE] Hello"):
            self.assertIsNone(bridge.eligible_chat(payload(text)))
    def test_automation(self):
        for text in ("Other: NWS Tornado Warning", "Other: [1/2] NWS Wind Advisory",
                     "Other: HNI WX Example City", "Other: EAS Alert"):
            self.assertIsNone(bridge.eligible_chat(payload(text)))
    def test_channel(self):
        self.assertIsNone(bridge.eligible_chat(payload(channel=0)))
        self.assertIsNone(bridge.eligible_chat({"text":"Direct message"}))
    def test_unsupported(self):
        self.assertIsNone(bridge.eligible_chat(payload(txt_type=1)))
        self.assertIsNone(bridge.eligible_chat(payload("No sender delimiter")))
        self.assertIsNone(bridge.eligible_chat(payload(stamp=None)))
    def test_unicode(self):
        item=bridge.eligible_chat(payload("EXAMPLE: "+"🌧️"*90))
        self.assertTrue(all(len(p.encode())<=bridge.MAX_BYTES for p in bridge.packets(item[1])))
    def test_weather_chat(self):
        self.assertIsNotNone(bridge.eligible_chat(payload("EXAMPLE: Is it raining?")))
if __name__=="__main__":
    unittest.main()
