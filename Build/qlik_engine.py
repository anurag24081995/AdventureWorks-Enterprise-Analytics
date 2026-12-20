"""
Minimal, dependency-light Qlik Engine JSON-RPC client (websocket-client).

Works against Qlik Sense Desktop (ws://localhost:4848/app/) and, with the
appropriate headers / certificates, against Qlik Sense Enterprise.
"""
from __future__ import annotations

import itertools
import json
from dataclasses import dataclass
from typing import Any

import websocket


class EngineError(RuntimeError):
    def __init__(self, method: str, error: dict):
        super().__init__(f"{method}: [{error.get('code')}] {error.get('message')} {error.get('parameter', '')}")
        self.error = error


@dataclass
class Handle:
    engine: "Engine"
    handle: int
    qtype: str = ""

    def call(self, method: str, **params: Any) -> dict:
        return self.engine.call(self.handle, method, params)

    def child(self, result: dict, key: str = "qReturn") -> "Handle":
        r = result[key]
        return Handle(self.engine, r["qHandle"], r.get("qType", ""))


class Engine:
    def __init__(self, url: str, headers: list[str] | None = None, timeout: int = 3600):
        self.ws = websocket.create_connection(url, header=headers or [], timeout=timeout,
                                              suppress_origin=True)
        self._ids = itertools.count(1)
        # Engine sends OnConnected first
        first = json.loads(self.ws.recv())
        if first.get("method") == "OnConnected" and first["params"].get("qSessionState") not in (
                "SESSION_CREATED", "SESSION_ATTACHED"):
            raise RuntimeError(f"Engine refused session: {first}")
        self.global_ = Handle(self, -1, "Global")

    def call(self, handle: int, method: str, params: dict | list | None = None) -> dict:
        rid = next(self._ids)
        self.ws.send(json.dumps({"jsonrpc": "2.0", "id": rid, "handle": handle,
                                 "method": method, "params": params if params is not None else {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") != rid:
                continue  # change notifications / progress
            if "error" in msg:
                raise EngineError(method, msg["error"])
            return msg.get("result", {})

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass
