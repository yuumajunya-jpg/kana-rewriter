"""Colab T4 model screen. Only synthetic Japanese text, independent of final evaluation."""
import gc
import os
os.environ['HF_HUB_DISABLE_XET'] = '1'
os.environ['HF_HUB_DOWNLOAD_TIMEOUT'] = '45'
os.environ['HF_HUB_DISABLE_PROGRESS_BARS'] = '1'
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM
from transformers.utils import logging

logging.disable_progress_bar()
CANDIDATES = {
    'LiquidAI/LFM2.5-1.2B-Base': '7453bca97ca1e67754c4035a4b4c584e1c9dd725',
    'LiquidAI/LFM2.5-1.2B-JP': '58ef35ca21bb2d3ef6e320a938765a9727aefc5d',
    'LiquidAI/LFM2.5-350M': '9921cd4d82c0e3986887aa4b376f9446729ef8a3',
    'tiiuae/Falcon-H1-0.5B-Base': '59fb76e8c5d3fc7441b062be638e1ba0afd5c687',
    'google/gemma-4-E2B': '433813a669639fd7eaa83155828e9000ed357d53',
    'Qwen/Qwen3.5-2B-Base': 'b1485b2fa6dfa1287294f269f5fb618e03d52d7c',
    'Qwen/Qwen3.5-0.8B-Base': 'dc7cdfe2ee4154fa7e30f5b51ca41bfa40174e68',
    'sbintuitions/sarashina2.2-0.5b': '5fb086c49f49824cfc93f09cc4ed5cd5917bef3d',
    'sbintuitions/sarashina2.2-1b': '3bb836ad7475ba192926be66651e4730825df7da',
    'llm-jp/llm-jp-3-1.8b': '60acda32e07c72b82ce5a73d60b21b3d65e0c810',
    'Qwen/Qwen3-1.7B-Base': 'ea980cb0a6c2ae4b936e82123acc929f1cec04c1',
}
MESSAGES = """本日は遠方よりお越しいただき誠にありがとうございました。
先日依頼した資料の準備状況はいかがでしょうか。
添付ファイルを開く際にはパスワードが必要です。
進行に遅れが生じており大変申し訳ございません。
発送が済みましたら伝票番号をお知らせください。
来週のご都合をお聞かせいただけますと幸いです。
契約内容に変更がないかご確認をお願いいたします。
見積書を二部郵送していただくことは可能でしょうか。
改めてこちらからご案内させていただきます。
本件に関するお問い合わせは私までお願いいたします。
今後ともどうぞよろしくお願いいたします。
ご不明な点がございましたらお気軽にご相談ください。
本日予定していた面接は来週に延期となりました。
来月の研修については全員参加を予定しています。
出席者が確定した段階で会場を予約してください。
今期の目標については次回の面談でお伝えします。
集計に時間がかかっているためもう少々お待ちください。
新しい手順書は共有フォルダに保存しました。
次の会議までに課題を整理しておいてください。
打ち合わせの前に一度内容を確認させてください。
本日の作業内容について簡単にご報告いたします。
社内で検討した結果今回は見送ることになりました。
販売実績は昨年度とほぼ同じ水準で推移しています。
夜間の作業につきましては別途ご相談させていただきます。
注文が集中しており通常よりもお時間をいただいております。
報告書の提出が遅れましたことをお詫び申し上げます。
差し支えなければ理由を教えていただけないでしょうか。
入金を確認できましたので領収書を発行いたします。
これまでの経緯は資料の最終ページに記載しております。
事前にお申し込みいただいた方を優先してご案内します。
対応が完了したら一覧表のステータスを更新してください。
今週分の作業時間を金曜日までに入力してください。""".splitlines()


def load_candidate(name):
    opts = dict(revision=CANDIDATES[name], token=False)
    if name.startswith('sbintuitions/'):
        from huggingface_hub import hf_hub_download
        import sentencepiece as sp
        tokenizer = sp.SentencePieceProcessor(model_file=hf_hub_download(name, 'tokenizer.model', **opts))
    else:
        tokenizer = AutoTokenizer.from_pretrained(name, **opts)
    engine = AutoModelForCausalLM.from_pretrained(name, dtype=torch.float16, **opts).cuda().eval()
    return tokenizer, engine


@torch.inference_mode()
def screen(tokenizer, engine):
    sp = hasattr(tokenizer, 'bos_id')
    pad = tokenizer.eos_id() if sp else tokenizer.eos_token_id or 0
    for d in (9, 5, 3, 0):
        rows = [(s[:-(d or len(s)//2)], s[-(d or len(s)//2):]) for s in MESSAGES]
        ids = [tokenizer.encode(a, add_bos=True) if sp else tokenizer.encode(a) for a,b in rows]
        width = max(map(len, ids))
        batch = torch.tensor([[pad]*(width-len(x))+x for x in ids], device='cuda')
        mask = torch.tensor([[0]*(width-len(x))+[1]*len(x) for x in ids], device='cuda')
        out = engine.generate(input_ids=batch, attention_mask=mask, do_sample=False,
                              max_new_tokens=12, pad_token_id=pad)
        gen = out[:, width:].tolist()
        text = tokenizer.decode(gen) if sp else tokenizer.batch_decode(gen, skip_special_tokens=True)
        lengths = [len(os.path.commonprefix([s, ref])) for s, (_, ref) in zip(text, rows)]
        print(d, sum(lengths), sum(n>0 for n in lengths), sum(n==len(b) for n,(_,b) in zip(lengths,rows)), flush=True)


def compare(names=CANDIDATES):
    for name in names:
        print(name, flush=True)
        try:
            pair = load_candidate(name)
            screen(*pair)
            del pair
        except Exception as exc:
            print(type(exc).__name__, str(exc)[:300])
        gc.collect()
        torch.cuda.empty_cache()


if __name__ == '__main__':
    compare()
