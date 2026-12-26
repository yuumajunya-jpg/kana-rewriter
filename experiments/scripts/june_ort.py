"""Experimental ONNX Runtime CPU prefill for June LFM2.5. Batch size one."""
from pathlib import Path
import numpy as np
import gguf
from onnx import helper as h, numpy_helper as nh
from kana_rewriter.core import Config

path = Path('build/june.onnx')
nodes, init = [], []


def const(a):
    key = 'c'+str(len(init))
    init.append(nh.from_array(np.asarray(a), key))
    return key


def op(kind,*args,n=1,**kw):
    names = [f'v{len(nodes)}_{i}' for i in range(n)]
    nodes.append(h.make_node(kind, [a if isinstance(a,str) else const(a) for a in args],names,**kw))
    return names if n>1 else names[0]


def linear(x,name):
    w = get(name)
    rows,cols = w.shape
    packed = np.empty((rows,cols//32,16),'uint8')
    scales = np.empty((rows,cols//32),'f')
    for i in range(0,rows,512):
        a = w[i:i+512].reshape(-1,cols//32,32)
        s = np.maximum(abs(a).max(-1)/7,1e-10)
        scales[i:i+512] = s
        q = (np.rint(a/s[:,:,None])+8).clip(0,15).astype('uint8')
        packed[i:i+512] = q[:,:,::2] | (q[:,:,1::2]<<4)
    return op('MatMulNBits',x,packed,scales.flatten(),domain='com.microsoft',K=cols,N=rows,bits=4,block_size=32)


def norm(x,key):
    return op('SimplifiedLayerNormalization',x,get(key),epsilon=1e-5,axis=-1)


def get(name):
    t = tensors[name+'.weight']
    if name == 'token_embd':
        return np.load('build/june-emb.npy', mmap_mode='r')
    return gguf.dequantize(t.data,t.tensor_type)


def split(x,n):
    return op('Split',x,n=n,num_outputs=n,axis=-1)


def rope(x):
    a,b = split(x,2)
    return op('Add',op('Mul',x,'cos'),op('Mul',op('Concat',op('Neg',b),a,axis=-1),'sin'))


def export():
    global tensors
    tensors = {t.name:t for t in gguf.GGUFReader('build/june-fused.gguf').tensors}
    emb = np.lib.format.open_memmap('build/june-emb.npy','w+','f',shape=(65536,2048))
    t = tensors['token_embd.weight']
    for i in range(0,65536,512):
        emb[i:i+512] = gguf.dequantize(t.data[i:i+512],t.tensor_type)
    del emb
    x = 'x'
    for i in range(16):
        p = f'blk.{i}.'
        y = norm(x,p+'attn_norm')
        if p+'attn_q.weight' in tensors:
            def heads(k,n):
                z = op('Reshape',linear(y,p+'attn_'+k),[-1,n,64])
                if k!='v':
                    z = rope(norm(z,p+'attn_'+k+'_norm'))
                z = op('Transpose',z,perm=[1,0,2])
                if n==8:
                    z = op('Reshape',op('Tile',op('Unsqueeze',z,[1]),[1,4,1,1]),[32,-1,64])
                return z
            q,k,v = heads('q',32),heads('k',8),heads('v',8)
            score = op('MatMul',q,op('Transpose',k,perm=[0,2,1]))
            att = op('Softmax',op('Add',op('Mul',score,np.float32(.125)),'mask'),axis=-1)
            z = op('Transpose',op('MatMul',att,v),perm=[1,0,2])
            z = linear(op('Reshape',z,[-1,2048]),p+'attn_output')
        else:
            b,c,u = split(linear(y,p+'shortconv.in_proj'),3)
            z = op('Unsqueeze',op('Transpose',op('Mul',b,u)),[0])
            z = op('Conv',z,get(p+'shortconv.conv')[:,None,:],pads=[2,0],group=2048)
            z = linear(op('Mul',c,op('Transpose',op('Squeeze',z,[0]))),p+'shortconv.out_proj')
        x = op('Add',x,z)
        if i==15:
            x = op('Gather',x,[-1],axis=0)
        y = norm(x,p+'ffn_norm')
        g = linear(y,p+'ffn_gate')
        y = op('Mul',op('Mul',g,op('Sigmoid',g)),linear(y,p+'ffn_up'))
        x = op('Add',x,linear(y,p+'ffn_down'))
    out = linear(norm(x,'token_embd_norm'),'token_embd')
    info = lambda k,s:h.make_tensor_value_info(k,1,s)
    graph = h.make_graph(nodes,'lfm2',[info('x',['n',2048]),info('cos',['n',1,64]),
        info('sin',['n',1,64]),info('mask',['n','n'])],[info(out,[1,65536])],init)
    model = h.make_model(graph,ir_version=10,opset_imports=[h.make_opsetid('',18),h.make_opsetid('com.microsoft',1)])
    path.write_bytes(model.SerializeToString())


if __name__=='__main__':
    export()

