import asyncio, sys, types, tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

with tempfile.TemporaryDirectory() as td:
    cfg=types.ModuleType("config"); cfg.DATA=Path(td); cfg.CHANNEL=1; cfg.CHANNEL_NAME="ExampleChannel"; cfg.BLOCK_NAMES=("TEST1","TEST-GATEWAY"); cfg.MESHCORE_PORT="fake"
    sys.modules["config"]=cfg
    import meshcore_bridge as bridge
    class FakeCommands:
        def __init__(self): self.out=[]; self.received=False
        async def get_channel(self,ch):
            return NS(type=NS(name="CHANNEL_INFO"),payload={"channel_name":"ExampleChannel"})
        async def get_msg(self,timeout):
            if not self.received:
                self.received=True
                return NS(type=NS(name="CHANNEL_MSG_RECV"),payload={"channel_idx":1,"txt_type":0,"sender_timestamp":123,"text":"EXAMPLE: Hello"})
            return NS(type=NS(name="NO_MORE_MSGS"),payload={})
        async def send_chan_msg(self,ch,text):
            self.out.append((ch,text))
            return NS(type=NS(name="MSG_OK"))
    class FakeRadio:
        def __init__(self): self.commands=FakeCommands()
        async def disconnect(self): pass
    radio=FakeRadio()
    class MeshCore:
        @staticmethod
        async def create_serial(port): return radio
    module=types.ModuleType("meshcore"); module.MeshCore=MeshCore
    sys.modules["meshcore"]=module
    sent=[]
    def fake_worker(inbox,stop):
        while not stop.is_set():
            try: sent.append(inbox.get(timeout=.05))
            except bridge.queue.Empty: pass
    handlers=[]
    class Server:
        def close(self): pass
        async def wait_closed(self): pass
    async def fake_server(handler, path, **kw):
        handlers.append(handler)
        Path(path).touch()
        return Server()
    class Writer:
        def __init__(self): self.data=b""
        def write(self,data): self.data+=data
        async def drain(self): pass
        def close(self): pass
        async def wait_closed(self): pass
    async def request(data):
        reader=asyncio.StreamReader()
        reader.feed_data(data)
        reader.feed_eof()
        writer=Writer()
        await handlers[0](reader,writer)
        assert b'"ok": true' in writer.data,writer.data
    async def run():
        bridge.ENABLE.touch()
        with patch.object(bridge,"forward_worker",fake_worker), patch.object(asyncio,"start_unix_server",fake_server):
            task=asyncio.create_task(bridge.run_listener())
            for i in range(100):
                if bridge.SOCKET.exists() and sent: break
                await asyncio.sleep(.02)
            assert sent and sent[0][1]=="[MC:EXAMPLE] Hello",sent
            await request(b'{"op":"ping"}\n')
            await request(b'{"op":"send","text":"test alert"}\n')
            assert radio.commands.out==[(1,"test alert")],radio.commands.out
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
            assert not bridge.SOCKET.exists()
    asyncio.run(run())
print("Mock receive + socket send test passed")
