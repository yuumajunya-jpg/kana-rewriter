"""Prepare review samples from Nablarch and separate comment research samples."""
import html
import json
import re
import zipfile
from pathlib import Path

root = Path("build/business-v2")


def split(text):
    if re.search(r"[<>#@＊*|{}\\\[\]`※]|https?://|図表|下記|以下のとおり|次のとおり", text):
        return
    if not re.match("[一-龥ぁ-んァ-ヶA-Za-z]", text):
        return
    for m in re.finditer("[。、]", text):
        left = text[:m.end()]
        right = re.split("(?<=[。？])", text[m.end():])[0]
        if 10 <= len(left) <= 300 and 10 <= len(right) <= 55 and right.endswith(("。","？")):
            if all((left+right).count(a)==(left+right).count(b) for a,b in ["「」","（）","()"]):
                return left,right


def save(name, items, note):
    seen = set()
    docs = set()
    lines = [note]
    with (root/(name+".jsonl")).open("w", encoding="utf8") as out:
        for text, doc, url, author, license_name in items:
            pair = split(text)
            if not pair or pair[1] in seen:
                continue
            left,right = pair
            seen.add(right)
            docs.add(doc)
            r = dict(left=left,right=right,doc=doc,url=url,author=author,license=license_name)
            print(json.dumps(r,ensure_ascii=False),file=out)
            lines.append(f"{len(seen)}. {left}**{right}**  \n   [{author}]({url}) {license_name}")
    (root/(name+".md")).write_text("\n\n".join(lines), encoding="utf8")
    print(name,len(seen),len(docs))


def tech():
    with zipfile.ZipFile(root/"nablarch.zip") as z:
        for f in sorted(z.namelist()):
            path = f.partition("/")[2]
            if path=="LICENSE.txt":
                (root/"nablarch-LICENSE.txt").write_bytes(z.read(f))
            if not path.startswith("ja/") or not path.endswith(".rst"):
                continue
            url = f"https://github.com/nablarch/nablarch-document/blob/{z.comment.decode()}/{path}"
            for block in re.split(r"\n\s*\n",z.read(f).decode("utf-8-sig")):
                if any(x.startswith((" ", "\t")) for x in block.strip("\n").splitlines()):
                    continue
                text = "".join(x.strip() for x in block.splitlines())
                if re.search(r"[:=]|---|^\d|^.{0,3}[.] |参照|サンプルコード",text):
                    continue
                yield text,path,url,"nablarch/nablarch-document","Apache-2.0"


def comments():
    for r in json.loads((root/"comments1.json").read_bytes())["items"]:
        text = html.unescape(r["body"]).replace("\u200c","").replace("\u200b","").strip()
        if len(text)>160 or r.get("content_license")!="CC BY-SA 4.0":
            continue
        url=f"https://ja.stackoverflow.com/posts/comments/{r['comment_id']}"
        yield text,r["post_id"],url,r["owner"]["display_name"],r["content_license"]


save("nablarch-review",tech(),"# 技術文書候補（改行を除去し、太字部分を続きとして抽出）")
save("comments-review",comments(),"# 技術Q&Aコメントの調査用。学習対象外。不可視文字を除去し、太字部分を続きとして抽出。")

