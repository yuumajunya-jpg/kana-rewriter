"""Check the custom recurrence against the actual exported Scan, including cache reuse."""
import sys
from pathlib import Path
import numpy as np
import onnx
from onnx import helper as h
import onnxruntime as ort


def session(dll):
    ops = [h.make_opsetid('', 18)]
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    model = onnx.load('build/qwen-ort/model.onnx', load_external_data=False)
    node = next(n for n in model.graph.node if n.op_type == 'Scan')
    if dll:
        opts.register_custom_ops_library(str(Path(dll).resolve()))
        node = h.make_node('QwenDelta', list(node.input), list(node.output), domain='kana')
        ops.append(h.make_opsetid('kana', 1))
    s, v, b = [16,128,128], ['n',16,1,128], ['n',16,1,1]
    def info(names, dims):
        return [h.make_tensor_value_info(name,1,d) for name,d in zip(names,dims,strict=True)]
    graph = h.make_graph([node], 'test', info(node.input,[s,v,v,v,b,b]),info(node.output,[s,v]))
    buf = h.make_model(graph, ir_version=10, opset_imports=ops).SerializeToString()
    return ort.InferenceSession(buf, opts, providers=['CPUExecutionProvider'])


def check(dll):
    sessions = [session(None), session(dll)]
    rng = np.random.default_rng(7)
    states = [rng.standard_normal((16,128,128), dtype='f')*.1]*2
    for n in (11, 1, 15, 1, 80):
        args = [rng.standard_normal((n,16,1,128), dtype='f')*.08 for _ in range(3)]
        args.extend(rng.random((n,16,1,1), dtype='f') for _ in range(2))
        outputs = []
        for sess, state in zip(sessions, states):
            saved = state.copy()
            outputs.append(sess.run(None, dict(zip([x.name for x in sess.get_inputs()], [state,*args]))))
            np.testing.assert_array_equal(state, saved)
        states = [x[0] for x in outputs]
        print(n, 'max state/output error', [float(np.max(abs(x-y))) for x,y in zip(*outputs)])
        for x,y in zip(*outputs):
            np.testing.assert_allclose(x,y,atol=1e-6,rtol=1e-5)


if __name__ == '__main__':
    check(sys.argv[1])
