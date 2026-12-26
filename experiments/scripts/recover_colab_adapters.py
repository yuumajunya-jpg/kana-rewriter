"""Recover verified adapters from a ZIP or exported Colab notebook without executing it."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile

HASHES = {
    'f9f35995646129103b382f8e87688e96715482788485b1b03b32b7638da779c0': 'kana-F440-96',
    '11551328f00f0b0dec4f0e00ad9a6e6b1bd0a5d180922b99e735ddc5d59fbbaf': 'kana-F440-256',
    '238f152786660d726360ea61443b681fefafd3905c7008a8fe5e6b0fab369765': 'kana-business-H',
    '0198ab1670406f2d264e174c2c6fd55ab54874fd57924e8c9ec646fc7fd05bb9': 'kana-business-K',
    '172338c13c5c87b6f0822c4b906ce8a079479aa2464523b2bc0071d944b7181d': 'kana-G16',
    'fe943f335a723ea0ed23daf7fe4c999b9b83323b1e7c41fa594469598022b17e': 'kana-repeat',
    '86eaba1a00a923fa8be00da19adb8c64f1b01755c1dfbae12936c80bc4ce70b6': 'kana-extended',
    'a88c2c89f31130b81874b2b571ac9248b9ed350c703cf07f36e9d4a5ffb29b0c': 'llmjp-real',
    '88044c00df067b51df170ec708960ac68b2f34cdb2e9bf05bd1955e6cb80a1e8': 'real-ja',
    '8723e93131c37768128203de5535e70182f00013dfecab4a3dce5b8f9e8fb071': 'small2',
    '0c5b391b239aafb6a7e949a24764c5f38c0b2ece5045f0d2bebddd55195a1fbf': 'llm2',
    '23ded7f382116bfae5a6d9c6dd13b54f89882ebf3c1e0dd4abb919815581ba89': 'pilot',
    'f590ddd6055c298d18bf17e927f520310a3c962bec1e013d8b88550eb8976529': 'repetition',
    'ebfd406d59ed8542d40d8e0b0575efc8a02bae36b9dffeac15b16b48d632186e': 'exact',
}


def archives(notebook):
    if notebook.suffix.lower() == '.zip':
        yield notebook.read_bytes()
        return
    for cell in json.loads(notebook.read_text(encoding='utf-8-sig'))['cells']:
        for output in cell.get('outputs', []):
            html = output.get('data', {}).get('text/html', '')
            for data in re.findall(r'data:application/zip;base64,([A-Za-z0-9+/=]+)', ''.join(html)):
                yield base64.b64decode(data, validate=True)


def recover(notebook, dest):
    found = set()
    for raw in archives(notebook):
        name = HASHES.get(hashlib.sha256(raw).hexdigest())
        if not name:
            continue
        folder = dest / name
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / 'artifact.zip'
        if file.exists() and file.read_bytes() != raw:
            raise FileExistsError(file)
        file.write_bytes(raw)
        with ZipFile(file) as archive:
            for member in archive.namelist():
                if member not in {'adapter_config.json', 'adapter_model.safetensors', 'business.json',
                                  'metrics.csv', 'revisions.json', 'metadata.json', 'evaluation.csv', 'comparison.csv', 'compare.csv'}:
                    continue
                target = folder / member
                contents = archive.read(member)
                if target.exists() and target.read_bytes() != contents:
                    raise FileExistsError(target)
                target.write_bytes(contents)
        found.add(name)
    return found


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('notebook', type=Path)
    parser.add_argument('--dest', type=Path, default=Path('models/kana150'))
    args = parser.parse_args()
    recovered = recover(args.notebook, args.dest)
    print('Verified:', sorted(recovered))
    if not recovered:
        raise SystemExit('No verified adapters found. Export the notebook with outputs.')
