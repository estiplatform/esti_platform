"""Teach the local model Esti's own job, on this computer only.

Only a small add-on (LoRA) is trained. The original model is held in 4-bit so it fits an 8 GB card, and is never changed.
Run with .tools/train/venv:  python train.py <base model folder> <data folder> <out folder> [passes] [max minutes]
"""
import json
import math
import os
import random
import sys
import time
from pathlib import Path

# Nothing is downloaded while training. The online speed-ups do not run on Windows anyway.
os.environ.update(USE_HUB_KERNELS="NO", HF_HUB_OFFLINE="1")
import torch  # noqa: E402
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

base, data, out = map(Path, sys.argv[1:4])
passes, minutes = float(sys.argv[4]) if len(sys.argv) > 4 else 1, float(sys.argv[5]) if len(sys.argv) > 5 else 120
LIMIT, GROUP, RATE = 4096, 4, 1e-4
torch.manual_seed(7)
random.seed(7)
torch.cuda.set_per_process_memory_fraction(.97)  # stop with an error rather than spill into the computer's memory

tok = AutoTokenizer.from_pretrained(base)


def load(name):
    rows = []
    for line in (data / f"{name}.jsonl").read_text("utf8").splitlines():
        x = json.loads(line)
        head = tok.apply_chat_template([{"role": "system", "content": x["system"]}, {"role": "user", "content": x["user"]}],
                                       tokenize=False, add_generation_prompt=True, enable_thinking=False)
        a, b = tok(head, add_special_tokens=False)["input_ids"], tok(x["answer"] + "<|im_end|>", add_special_tokens=False)["input_ids"]
        if len(a) + len(b) <= LIMIT:
            rows.append((a, b))
    return rows


train, check = load("train"), load("check")
print(f"{len(train)} examples, longest {max(len(a) + len(b) for a, b in train)} tokens", flush=True)
model = AutoModelForCausalLM.from_pretrained(base, device_map={"": 0}, dtype=torch.bfloat16, low_cpu_mem_usage=True, quantization_config=BitsAndBytesConfig(
    load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16))
print(type(model).__name__, f"{torch.cuda.memory_allocated() / 1e9:.1f} GB loaded", flush=True)
for p in model.parameters():
    p.requires_grad_(False)
model.config.use_cache = False
model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
# The recurrent layers are left alone: only parts that convert exactly for Ollama are trained.
model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.0, target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
model.enable_input_require_grads()
for p in model.parameters():
    if p.requires_grad:
        p.data = p.data.float()
model.print_trainable_parameters()
inner = model.get_base_model()


def loss_of(a, b):
    """The score covers the answer only, and only those positions go through the (very wide) output layer."""
    ids = torch.tensor([a + b], device="cuda")
    with torch.autocast("cuda", dtype=torch.bfloat16):
        h = inner.model(input_ids=ids, use_cache=False).last_hidden_state[0, len(a) - 1:-1]
    want, total = ids[0, len(a):], 0.0
    for k in range(0, len(want), 256):
        total = total + torch.utils.checkpoint.checkpoint(lambda x, y: F.cross_entropy(inner.lm_head(x).float(), y, reduction="sum"), h[k:k + 256], want[k:k + 256], use_reentrant=False)
    return total / len(want)


def score():
    model.eval()
    with torch.no_grad():
        s = sum(loss_of(a, b).item() for a, b in check) / len(check)
    model.train()
    return s


opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=RATE, weight_decay=0.0)
order = [i for _ in range(math.ceil(passes)) for i in random.sample(range(len(train)), len(train))][:int(passes * len(train))]
steps = len(order) // GROUP
sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1, (s + 1) / 10) * max(.05, .5 * (1 + math.cos(math.pi * s / steps))))
t0, run = time.time(), []
print(f"before: {score():.4f} on the practice sheets kept back ({time.time() - t0:.0f} s)", flush=True)
t0 = time.time()
for s in range(steps):
    for i in order[s * GROUP:(s + 1) * GROUP]:
        l = loss_of(*train[i]) / GROUP
        l.backward()
        run.append(l.item() * GROUP)
    torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
    opt.step()
    sched.step()
    opt.zero_grad(set_to_none=True)
    gone = (time.time() - t0) / 60
    if s % 10 == 0 or s == steps - 1:
        print(f"step {s + 1}/{steps}  score {sum(run[-40:]) / len(run[-40:]):.4f}  {gone:.1f} min  {torch.cuda.max_memory_allocated() / 1e9:.1f} GB", flush=True)
    if s % 50 == 49:
        model.save_pretrained(out)
    if gone > minutes:
        print("time limit reached", flush=True)
        break
model.save_pretrained(out)
print(f"after: {score():.4f} on the practice sheets kept back", flush=True)
