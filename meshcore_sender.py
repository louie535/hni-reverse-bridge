#!/usr/bin/env python3
"""Existing HNI v3 MeshCore sender, now via the exclusive local radio owner."""
import sys
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--radio-send":
        from meshcore_bridge import client
        client(sys.argv[2])
    elif sys.argv[1:] == ["--radio-check"]:
        from meshcore_bridge import client
        client()
    else:
        from sender import main
        main("meshcore")
