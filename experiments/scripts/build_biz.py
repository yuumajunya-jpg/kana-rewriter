"""Build standalone Colab scripts using the project training and evaluation routines."""
from pathlib import Path


def source(name):
    return Path('scripts',name+'.py').read_text('utf8')


if __name__ == '__main__':
    fit = source('long_fit').split('\nrows = sorted')[0]
    fit = fit.replace("8 if tag=='short' else (2 if max(len(a)+len(b) for a,b in batch)<480 else 1)",'8')
    Path('build/bizfit.py').write_text(fit+source('biz_recipe'),'utf8')
    ev = source('long_eval').split('outcomes =')[0].replace('(128,512)','(128,)')
    Path('build/bizeval.py').write_text(ev+"""
groups = test
test = [pair for group in groups.values() for pair in group]
outcomes = {name:list(evaluate(name))[0] for name in ('scale','public','office')}
json.dump(dict(groups=groups,outputs=outcomes),open('/content/biz-results.json','w'),ensure_ascii=False)
test = groups
""",'utf8')
