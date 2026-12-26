"""Run after scale_train on Colab. Evaluate averaged LoRA factors on development only."""
import torch.nn.functional as F


def compare_factors():
    tok, net = load_candidate(NAME)
    net.requires_grad_(False)
    weights = {}
    mapping = dict(w1='gate', w2='down', w3='up', gate_proj='gate', down_proj='down', up_proj='up')

    def hook(key):
        def add(module, args, output):
            return output + 2*F.linear(F.linear(args[0], weights[key+'.lora_a']), weights[key+'.lora_b'])
        return add

    for key, layer in net.named_modules():
        m = re.fullmatch(r'model\.layers\.(\d+)\.(?:feed_forward|mlp)\.(\w+)', key)
        if m and m[2] in mapping:
            layer.register_forward_hook(hook(f'blk.{m[1]}.ffn_{mapping[m[2]]}.weight'))
    runs = ['scalem1','scalem2','scalem3','scalem4']
    for label,tags in [(t,[t]) for t in runs]+[('scale-avg',runs),('scale-late',runs[1:])]:
        files = [dict(np.load('/content/mail-'+tag+'.npz')) for tag in tags]
        mean = {k:np.mean([f[k] for f in files],axis=0,dtype=np.float32).astype(np.float16) for k in files[0]}
        weights.update({k:torch.from_numpy(v).cuda() for k,v in mean.items()})
        if len(tags)>1:
            np.savez('/content/mail-'+label+'.npz',**mean)
        print(label,flush=True)
        screen(tok, net)


MESSAGES = [a+b for _,a,b in list(points(dev))[::4]]
print(len(MESSAGES),sum(17+len(s)//2 for s in MESSAGES))
compare_factors()

for f in sorted(Path('/content').glob('mail-scale*.npz')):
    print(f.name, hashlib.sha256(f.read_bytes()).hexdigest())
print('new overlap',sum(hashlib.sha256(s.encode()).hexdigest() in new_hashes for s in corpus+pool))
