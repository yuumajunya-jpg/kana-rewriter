"""Measure stale worker occupancy after a new keystroke during prefill."""
from threading import Event, Thread
from time import perf_counter, sleep
import numpy as np
from kana_rewriter.completion import PredictionCancel
from scripts.benchmark_qwen_caret import cases, Config, load_predictor
from kana_rewriter.core import ConversionCancelled


def main():
    model=load_predictor(Config.load('config.qwen-onnx.toml'))
    prompts=[p for i,p,_ in cases() if len(p)==80 and i%8==0][:10]
    original=model.session.run
    next(model.generate(prompts[0],Event()),None)
    samples=[[],[]]
    for i,prompt in enumerate(prompts):
        for interrupt in ([0,1] if i%2==0 else [1,0]):
            cancel,started=(PredictionCancel() if interrupt else Event()),Event()
            def run(outputs,feed,*args):
                started.set()
                return original(outputs,feed,*args)
            model.session.run=run
            model.states.clear()
            def stop():
                if started.wait(3):
                    sleep(.035)
                    stamp.append(perf_counter())
                    cancel.set()
            stamp=[]
            thread=Thread(target=stop)
            thread.start()
            try:
                next(model.generate(prompt,cancel),None)
            except ConversionCancelled:
                samples[interrupt].append((perf_counter()-stamp[0])*1000)
            finally:
                thread.join()
            assert not model.states
    model.session.run=original
    print('cancel to return P50/P90',np.percentile(samples,[50,90],axis=1).round(1))
    print('recovery',next(model.generate('いつも大変お世話になって',Event()),None))


if __name__=='__main__':
    main()
