"""Build a separate graph for the experimental Qwen CPU operator."""
from pathlib import Path
import onnx
from onnx import helper as h


def export():
    root = Path('build/qwen-ort')
    model = onnx.load(root/'model.onnx', load_external_data=False)
    model.opset_import.append(h.make_opsetid('kana', 1))
    count = 0
    for node in model.graph.node:
        if node.op_type == 'Scan':
            assert len(node.input) == 6 and len(node.output) == 2
            node.CopyFrom(h.make_node('QwenDelta', list(node.input), list(node.output), domain='kana'))
            count += 1
    assert count == 18
    onnx.save(model, root/'delta.onnx')


if __name__ == '__main__':
    export()
