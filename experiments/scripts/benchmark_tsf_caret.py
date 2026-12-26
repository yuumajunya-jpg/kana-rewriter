"""Time the next TSF caret sampling attempt in a hidden Windows fixture.

The hidden window cannot validate a foreground caret. Measure notification
latency (including negative samples), not time to a rendered prediction.
"""
import argparse
import ctypes as C
from pathlib import Path
import random
import time
import numpy as np
from kana_rewriter.tsf_edit import NativeEditProbe, EditPacket
from tests.test_tsf_edit import EditFixture


class Probe(NativeEditProbe):
    def _poll(self):
        with self.lock:
            packet = EditPacket()
            events = []
            while self.dll.PollProbe(C.byref(packet)):
                events.append((packet.kind, time.perf_counter(), packet.hr))
            return events


def measure(dll):
    with EditFixture() as fixture:
        probe = Probe(fixture.tid, dll)
        probe.watch_chars = 80
        probe.start()
        rng = random.Random(19)
        def sample(start):
            while time.perf_counter() - start < 2:
                for kind, stamp, hr in probe.pump.drain():
                    if kind==10 and stamp >= start:
                        return (stamp-start)*1000
                time.sleep(.001)
            raise TimeoutError('no sample')
        try:
            sample(time.perf_counter())
            for label, setup, command in [('selection','reset','movecaret'),
                                           ('commit','begin','commitcaret'),
                                           ('delete','contextcase','deletesuffix')]:
                elapsed = []
                for _ in range(25):
                    fixture.command('reset')
                    if setup!='reset':
                        fixture.command(setup)
                    time.sleep(rng.uniform(.025,.135))
                    probe.pump.drain()
                    start = time.perf_counter()
                    fixture.command(command)
                    elapsed.append(sample(start))
                print(label,'p50/p90 ms',np.percentile(elapsed,[50,90]).round(1))
        finally:
            probe.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dll',type=Path)
    measure(parser.parse_args().dll)


