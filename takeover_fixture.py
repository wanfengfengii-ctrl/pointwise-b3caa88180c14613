import argparse
import json
from tempfile import TemporaryDirectory
from threading import Event

from demo import exchange, receipt_path
from program.service import create_service, running_server, serve


class HeldCall:
    def __init__(self, call, *, phase, drop=False):
        if phase not in ("before", "after"):
            raise ValueError("phase must be before or after")
        self.call = call
        self.phase = phase
        self.drop = drop
        self.entered = Event()
        self.release = Event()

    def _hold(self):
        self.entered.set()
        if not self.release.wait(8):
            raise RuntimeError("test did not release its gate")
        if self.drop:
            raise TimeoutError("delivery fixture discarded the message")

    def __call__(self, *args, **kwargs):
        if self.phase == "before":
            self._hold()
        result = self.call(*args, **kwargs)
        if self.phase == "after":
            self._hold()
        return result


def exercise(send, mode):
    round_id = "old-street"
    program_id = "huaili"
    positional = mode == "v2"

    def post(path, expected=200, **body):
        code, result = send("POST", path, body)
        if code != expected:
            raise AssertionError((path, expected, code, result))
        return result

    def mic(action, request_id, expected=200, **extra):
        return post("/mic", expected, action=action, round_id=round_id,
                    request_id=request_id, **extra)

    def tick(turn_id, tick_id, position, expected=200):
        extra = {"position": position} if positional else {}
        return post("/ticks", expected, round_id=round_id, turn_id=turn_id,
                    tick_id=tick_id, sound=True, **extra)

    def clip(expected=200):
        return post("/closeouts", expected, round_id=round_id, program_id=program_id,
                    request_id="clip")

    post("/rounds/open", program_id=program_id, round_id=round_id, request_id="open")
    mic("open", "main", **({"position_start": 1} if positional else {}))
    for position in range(1, 5):
        tick("main", f"M{position}", position)
    clip(202)
    receipts = {}

    if positional:
        tick("main", "M6", 6, 202)
        takeover = post("/mic/takeover", round_id=round_id, turn_id="main", request_id="backup")
        assert (takeover["turn_id"], takeover["cutoff_position"]) == ("backup", 4), takeover
        receipts["backup"] = takeover
        clip(202)
        repeated = tick("backup", "B4", 4)
        assert (repeated["status"], repeated["turn_id"], repeated["tick_id"], repeated["sequence"]) == (
            "played", "main", "M4", 4,
        ), repeated
        tick("backup", "B6", 6, 202)
        filled = tick("backup", "B5", 5)
        assert (filled["sequence"], filled["played_seconds"]) == (5, 6), filled
        released = tick("backup", "B6", 6)
        assert (released["turn_id"], released["tick_id"], released["sequence"]) == (
            "backup", "B6", 6,
        ), released
        tick("main", "M7", 7, 409)
    else:
        mic("stop", "stop-main", turn_id="main")
        if mode == "v1-gap":
            receipts["clip"] = clip()
            assert receipts["clip"]["artifact"]["played_seconds"] == 4, receipts
            refused = mic("open", "backup", 409)
            assert refused["reason"] == "round_no_longer_current", refused
            return receipts
        mic("open", "backup")
        for position in (4, 6, 5):
            tick("backup", f"B{position}", position)

    mic("stop", "stop-backup", turn_id="backup")
    receipts["clip"] = clip()
    artifact = receipts["clip"]["artifact"]
    expected = list(zip(["main"] * 4, ("M1", "M2", "M3", "M4")))
    expected.extend(("backup", original) for original in (("B5", "B6") if positional else ("B4", "B6", "B5")))
    observed = [(item["turn_id"], item["tick_id"]) for item in artifact["ticks"]]
    assert observed == expected and artifact["played_seconds"] == len(expected), artifact
    assert [item["sequence"] for item in artifact["ticks"]] == list(range(1, len(expected) + 1)), artifact
    if positional:
        assert [item["position"] for item in artifact["ticks"]] == list(range(1, 7)), artifact
    return receipts


def run(mode):
    with TemporaryDirectory(prefix="huaili-takeover-") as directory:
        with running_server(create_service(directory, sample=True)) as address:
            def send(method, path, body):
                return exchange(address, method, path, body)

            originals = exercise(send, mode)
        with running_server(create_service(directory, sample=True)) as address:
            for key, original in originals.items():
                reply = exchange(address, "GET", receipt_path(key))
                assert reply == (200, original), (key, reply)
    print("POINTWISE_SCENARIO " + json.dumps({"mode": mode, "receipts": originals}, ensure_ascii=False))


def serve_fixture(host, port, directory):
    if host != "127.0.0.1":
        raise SystemExit("host must be 127.0.0.1")
    with serve(create_service(directory, sample=True), port) as server:
        class ReadyHandler(server.RequestHandlerClass):
            def do_GET(self):
                if self.path == "/healthz":
                    self._send(200, {"status": "ok"})
                else:
                    super().do_GET()

        server.RequestHandlerClass = ReadyHandler
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    subcommands = parser.add_subparsers(dest="mode", required=True)
    for mode in ("v1", "v1-gap", "v2"):
        subcommands.add_parser(mode)
    server = subcommands.add_parser("serve")
    server.add_argument("host")
    server.add_argument("port", type=int)
    server.add_argument("--directory", default="state")
    args = parser.parse_args()
    if args.mode == "serve":
        serve_fixture(args.host, args.port, args.directory)
    else:
        run(args.mode)


if __name__ == "__main__":
    main()
