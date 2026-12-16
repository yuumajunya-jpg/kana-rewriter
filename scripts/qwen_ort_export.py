"""Qwen3.5 text-only single-sequence ONNX export with explicit hybrid state."""
from scripts.qwen_ort_pack import cfg,root
import json
import gguf
import numpy as np
from onnx import helper as h,numpy_helper as nh,TensorProto


def info(name,dims):
    return h.make_tensor_value_info(name,1,dims)


def recurrence():
    state=[16,128,128]
    vec=[16,1,128]
    scalar=[16,1,1]
    ins=[info(n,dims) for n,dims in zip(('state','q','k','v','beta','decay'),[state,vec,vec,vec,scalar,scalar])]
    nodes=[]
    def emit(kind,a,b,y):
        nodes.append(h.make_node(kind,[a,b],[y]))
    emit('Mul','state','decay','prev')
    emit('MatMul','k','prev','pred')
    emit('Sub','v','pred','err')
    emit('Mul','err','beta','update')
    nodes.append(h.make_node('Transpose',['k'],['kt'],perm=[0,2,1]))
    emit('MatMul','kt','update','delta')
    emit('Add','prev','delta','next')
    emit('MatMul','q','next','out')
    return h.make_graph(nodes,'delta',ins,[info('next',state),info('out',vec)])


def export(cfg=cfg, root=root, adapter=None, filename='model.onnx'):
    index=json.loads((root/'index.json').read_text())
    tensors={t.name:t.data for t in gguf.GGUFReader(cfg.completion_model_path).tensors if t.tensor_type.name=='F32'}
    if adapter is None and not cfg.completion_lora_path:
        factors={}
    elif adapter is None:
        factors={t.name:t.data.T.astype('f') for t in gguf.GGUFReader(cfg.completion_lora_path).tensors}
    else:
        with np.load(adapter, allow_pickle=False) as weights:
            factors={k:v.T.astype('f') for k,v in weights.items()}
        assert len(factors)==144
    nodes,init=[],[]
    ins=[info('x',['n',index['token_embd.weight'][2]]),info('cos',['n',1,64]),info('sin',['n',1,64]),info('mask',['n','total'])]
    outs=[]
    def const(a):
        key='c'+str(len(init))
        init.append(nh.from_array(np.asarray(a),key))
        return key
    def ext(dtype,offset,size,shape):
        t=TensorProto(name='w'+str(len(init)),data_type=dtype,dims=shape,data_location=TensorProto.EXTERNAL)
        for k,v in [('location','matrices.bin'),('offset',offset),('length',size)]:
            t.external_data.add(key=k,value=str(v))
        init.append(t)
        return t.name
    def op(kind,*args,count=1,**kw):
        names=[f'y{len(nodes)}_{i}' for i in range(count)]
        nodes.append(h.make_node(kind,[a if isinstance(a,str) else const(a) for a in args],names,**kw))
        return names[0] if count==1 else names
    def linear(x,key):
        name=key+'.weight'
        offset,n,k=index[name]
        data=ext(2,offset,n*k//2,[n,k//32,16])
        scales=ext(1,offset+n*k//2,n*k//8,[n*k//32])
        y=op('MatMulNBits',x,data,scales,domain='com.microsoft',K=k,N=n,bits=4,block_size=32,accuracy_level=4)
        if name+'.lora_a' in factors:
            a,b=[factors.pop(name+'.lora_'+s) for s in 'ab']
            y=op('Add',y,op('MatMul',op('MatMul',x,a),b*2))
        return y
    def mul(x,y):
        return op('Mul',x,y)
    def silu(x):
        return mul(x,op('Sigmoid',x))
    def norm(x,key):
        return op('SimplifiedLayerNormalization',x,tensors[key+'.weight'],axis=-1,epsilon=1e-6)
    def reshape(x,*dims):
        return op('Reshape',x,list(dims))
    def l2(x):
        return op('Div',x,op('Sqrt',op('Add',op('ReduceSum',mul(x,x),[-1],keepdims=1),np.float32(1e-6))))
    def past(name,dims):
        ins.append(info(name,dims))
        return name
    def save(y,dims):
        outs.append(info(y,dims))
        return y
    def rotary(x):
        a,b,c=op('Split',x,[32,32,192],count=3,axis=-1)
        z=op('Concat',a,b,axis=-1)
        r=op('Concat',op('Neg',b),a,axis=-1)
        return op('Concat',op('Add',mul(z,'cos'),mul(r,'sin')),c,axis=-1)
    def attention(y,p):
        q,g=op('Split',reshape(linear(y,p+'attn_q'),-1,8,512),num_outputs=2,axis=-1,count=2)
        q=rotary(norm(q,p+'attn_q_norm'))
        q=op('Transpose',q,perm=[1,0,2])
        def kv(s):
            v=reshape(linear(y,p+'attn_'+s),-1,2,256)
            if s=='k':
                v=rotary(norm(v,p+'attn_k_norm'))
            v=op('Concat',past(p+s,['past',2,256]),v,axis=0)
            save(v,['total',2,256])
            v=op('Transpose',v,perm=[1,0,2])
            return reshape(op('Tile',op('Unsqueeze',v,[1]),[1,4,1,1]),8,-1,256)
        k,v=kv('k'),kv('v')
        score=op('MatMul',q,op('Transpose',k,perm=[0,2,1]))
        prob=op('Softmax',op('Add',mul(score,np.float32(1/16)),'mask'),axis=-1)
        z=op('Transpose',op('MatMul',prob,v),perm=[1,0,2])
        return linear(reshape(mul(z,op('Sigmoid',g)),-1,2048),p+'attn_output')
    def recurrent(y,p):
        x=linear(y,p+'attn_qkv')
        x=op('Concat',past(p+'conv',[3,6144]),x,axis=0)
        save(op('Slice',x,[-3],[2147483647],[0]),[3,6144])
        x=op('Unsqueeze',op('Transpose',x),[0])
        x=op('Conv',x,tensors[p+'ssm_conv1d.weight'][:,None,:],group=6144)
        x=silu(op('Transpose',op('Squeeze',x,[0])))
        q,k,v=[reshape(z,-1,16,1,128) for z in op('Split',x,num_outputs=3,count=3,axis=1)]
        q=mul(l2(q),np.float32(128**-.5))
        beta=op('Sigmoid',linear(y,p+'ssm_beta'))
        dt=op('Softplus',op('Add',linear(y,p+'ssm_alpha'),tensors[p+'ssm_dt.bias']))
        decay=op('Exp',mul(dt,tensors[p+'ssm_a']))
        state=[16,128,128]
        last,out=op('Scan',past(p+'state',state),q,l2(k),v,reshape(beta,-1,16,1,1),
                    reshape(decay,-1,16,1,1),num_scan_inputs=5,count=2,body=recurrence())
        save(last,state)
        out=reshape(norm(out,p+'ssm_norm'),-1,2048)
        return linear(mul(out,silu(linear(y,p+'attn_gate'))),p+'ssm_out')
    x='x'
    for i in range(24):
        p=f'blk.{i}.'
        fn=attention if i%4==3 else recurrent
        x=op('Add',x,fn(norm(x,p+'attn_norm'),p))
        if i==23:
            x=op('Gather',x,[-1],axis=0)
        y=norm(x,p+'post_attention_norm')
        z=mul(silu(linear(y,p+'ffn_gate')),linear(y,p+'ffn_up'))
        x=op('Add',x,linear(z,p+'ffn_down'))
    assert not factors
    logits=linear(norm(x,'output_norm'),'token_embd')
    graph=h.make_graph(nodes,'qwen35',ins,[info(logits,[1,248320])]+outs,init)
    model=h.make_model(graph,ir_version=10,opset_imports=[h.make_opsetid('',18),h.make_opsetid('com.microsoft',1)])
    (root/filename).write_bytes(model.SerializeToString())


if __name__=='__main__':
    export()
