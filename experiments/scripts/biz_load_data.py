from huggingface_hub import hf_hub_download
import pyarrow.parquet as pq
piifile = hf_hub_download('nvidia/Nemotron-PII-Japan','data.parquet',repo_type='dataset',revision='a074898c902870f2830b521cfac8a1482515374f',token=False)
table = pq.ParquetFile(piifile)
