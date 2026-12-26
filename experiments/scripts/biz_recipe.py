import random
import json

dev['chat'] = [
    ('了解しました。','あとで見ておきます。'),('少し遅れそうです。','先に進めてください。'),
    ('この資料って、','どこにありますか？'),('今からでも','大丈夫でしょうか？'),
    ('確認が遅くなって','すみません！'),('さっきの修正、','反映されてます。'),
    ('来週どこかで','相談させてください。'),('急ですみませんが、','本日は早退します。')]
dev['report'] = [
    ('検証を行った結果、','影響は確認されなかった。'),('議事の概要は','次のとおりである。'),
    ('資料に基づき、','事務局から説明があった。'),('今後の課題として、','人員の確保が挙げられる。'),
    ('予定していた作業を','すべて完了した。'),('本事業では、','地域の活性化を目指す。'),
    ('試験期間中に','問題は発生しなかった。'),('需要の増加に伴い、','事業の拡大を検討している。')]
validation = [[encode(pair,128) for pair in group] for group in dev.values()]
for tag, counts in [('public',dict(procedure=1600,technical=448)),
                    ('office',dict(procedure=320,technical=304,external=280,internal=280,
                                   chat=352,report=160,incident=352))]:
    r = random.Random(820)
    examples = [encode(pair,128) for name,n in counts.items() for pair in r.sample(train[name],n)]
    assert len(examples)==2048
    examples.sort(key=lambda pair:len(pair[0])+len(pair[1]))
    batches = [examples[i:i+16] for i in range(0,len(examples),16)]
    r.shuffle(batches)
    tune(tag,batches,validation)
