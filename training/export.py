"""Turn the trained add-on into a file Ollama can put on top of the original model.
python export.py <add-on folder> <out.gguf>"""
import json
import re
import sys
from pathlib import Path

import gguf
import numpy as np
from safetensors import safe_open

src, out = Path(sys.argv[1]), sys.argv[2]
cfg = json.loads((src / "adapter_config.json").read_text("utf8"))
NAMES = {"self_attn.q_proj": "attn_q", "self_attn.k_proj": "attn_k", "self_attn.v_proj": "attn_v", "self_attn.o_proj": "attn_output",
         "mlp.gate_proj": "ffn_gate", "mlp.up_proj": "ffn_up", "mlp.down_proj": "ffn_down"}
w = gguf.GGUFWriter(out, "qwen35")
w.add_type("adapter")
w.add_string("adapter.type", "lora")
w.add_float32("adapter.lora.alpha", float(cfg["lora_alpha"]))
n = 0
with safe_open(src / "adapter_model.safetensors", "np") as f:
    for k in sorted(f.keys()):
        m = re.search(r"layers\.(\d+)\.(.+)\.lora_([AB])\.weight$", k)
        w.add_tensor(f"blk.{m[1]}.{NAMES[m[2]]}.weight.lora_{m[3].lower()}", f.get_tensor(k).astype(np.float32))
        n += 1
w.write_header_to_file()
w.write_kv_data_to_file()
w.write_tensors_to_file()
w.close()
print(n, "tensors written")
