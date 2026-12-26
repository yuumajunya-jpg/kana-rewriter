"""Package the selected examples and runner for one Colab exec call."""
from pathlib import Path


def write_job(tag, train, dev):
    source = Path("scripts/focus_fit.py").read_text("utf8")
    data = dict(train=train, dev=dev)
    job = f"tag={tag!r}\njob={data!r}\n" + source
    compile(job, tag, "exec")
    Path(f"build/{tag}-fit.py").write_text(job, "utf8")
