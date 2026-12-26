"""Combine parallel Qwen MatMulNBits projections without requantizing weights."""
from collections import defaultdict
from pathlib import Path

import onnx
from onnx import helper as h


def fuse(source, target, min_width=0):
    model = onnx.load(source, load_external_data=False)
    graph = model.graph
    tensors = {t.name: t for t in graph.initializer}
    groups = defaultdict(list)
    for node in graph.node:
        if node.op_type == 'MatMulNBits' and next(a.i for a in node.attribute if a.name == 'N') >= min_width:
            groups[node.input[0]].append(node)
    removed = set()
    nodes = []
    weights = target.with_suffix('.bin')
    if target.exists() or weights.exists():
        raise FileExistsError(target)
    with weights.open('xb') as stream:
        for node in graph.node:
            group = groups.get(node.input[0], []) if node.input else []
            if node.op_type != 'MatMulNBits' or len(group) < 2 or node not in group:
                nodes.append(node)
                continue
            if node.output[0] != group[0].output[0]:
                continue
            attrs = [{a.name: a.i for a in item.attribute} for item in group]
            sizes = [a.pop('N') for a in attrs]
            assert all(a == attrs[0] for a in attrs)
            prefix = node.output[0] + '_merged'
            inputs = [node.input[0]]
            for idx in (1, 2):
                parts = [tensors[item.input[idx]] for item in group]
                offset = stream.tell()
                for part in parts:
                    ext = {entry.key: entry.value for entry in part.external_data}
                    with (source.parent / ext['location']).open('rb') as f:
                        f.seek(int(ext['offset']))
                        data = f.read(int(ext['length']))
                        assert len(data) == int(ext['length'])
                        stream.write(data)
                    removed.add(part.name)
                tensor = graph.initializer.add()
                tensor.CopyFrom(parts[0])
                tensor.name = prefix + str(idx)
                tensor.dims[0] = sum(p.dims[0] for p in parts)
                for entry in tensor.external_data:
                    entry.value = dict(location=weights.name, offset=str(offset),
                                       length=str(stream.tell()-offset))[entry.key]
                inputs.append(tensor.name)
            nodes.append(h.make_node('MatMulNBits', inputs, [prefix], domain=node.domain,
                                     N=sum(sizes), **attrs[0]))
            split = prefix + '_sizes'
            graph.initializer.append(h.make_tensor(split, onnx.TensorProto.INT64, [len(sizes)], sizes))
            nodes.append(h.make_node('Split', [prefix, split], [item.output[0] for item in group], axis=1))
    kept = [t for t in graph.initializer if t.name not in removed]
    del graph.initializer[:]
    graph.initializer.extend(kept)
    del graph.node[:]
    graph.node.extend(nodes)
    onnx.save(model, target)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--min-width', type=int, default=0)
    args = parser.parse_args()
    root = Path('build/qwen-ort')
    suffix = str(args.min_width) if args.min_width else ''
    fuse(root / 'model.onnx', root / f'merged{suffix}.onnx', args.min_width)
