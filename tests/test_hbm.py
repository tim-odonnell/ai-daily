#!/usr/bin/env python3
"""HBM-unlock detector cases: python3 tests/test_hbm.py  (exit 1 on any failure). Standard library only."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bin'))
import hwradar as R  # noqa: E402

# real README excerpt (mintoriakamoto/CMP100-210xFULLTENSORSxGEN3x1): a tensor-core/PCIe unlock that mentions the STOCK 16 GB
CMP100_README = 'CMP100 210xFULLTENSORSxGEN3x1 Boot-time Tensor-core + PCIe Gen3 unlock for NVIDIA CMP 100-210 (GV100) gn="center"><b>cmp100-unlock</b> &nbsp;·&nbsp; 86 TFLOP/s of FP16 tensor cores, one <code>install.sh</code> away</p>\n\n---\n\nBoot-time Tensor-core and PCIe Gen3 unlock for the NVIDIA **CMP 100-210**: a locked-down\nGV100 that becomes a cheap 16 GB Volta for local LLMs and training once unlocked\n(PCI IDs `10de:1d84` and `10de:1df4`, stock proprietary driver). Gen3 is the default\nsince 1.1.0; the older signed-write Gen2 path is kept as a fallback.\n\n    git clone https://github.com/mintoriakamoto/cmp1'

POSITIVE = [
    "Flashed my Tesla V100 16GB with the SXM2 32GB vbios and nvidia-smi now shows 32GB, stable in gpu_burn",
    "V100 16G 解锁 32G 成功，实测显存可用",
    "Someone on the forum claims the V100 16GB can be unlocked to 32GB, anyone tried?",
    "MI50 16GB to 32GB HBM2 mod works on Linux",
    "Titan V 12GB -> 16GB memory unlock via fuse patch",
    "Radeon VII memory unlock: 16GB to 32GB HBM2 confirmed",
    "P100 12GB unlocked to 16GB HBM2 with a vbios crossflash",
    "Cmpunlocker – Unlock Full GA100 Compute and 64GB HBM2e on the Nvidia CMP 170HX",
    "Is there a way to unlock the HBM on the V100 PCIe?",
    "unlock/memory.py: expand 80GB candidate probe set; pipeline from A100 dump to CMP 170HX",
]
NEGATIVE = [
    "Selling Tesla V100 32GB SXM2, $400 each",
    "V100 vs A100 benchmark for LLM inference",
    "How to unlock your phone bootloader, 32GB storage",
    "Titan V review: still a great card in 2026",
    "Our cluster has 64 A100 80GB GPUs",
    "MI50 32GB price drops to $150 on eBay",
    "RTX 4090 24GB vs 3090 for local llm",
    CMP100_README,
    "Tensor core unlock for the V100 16GB, PCIe gen3 works",
    "PCIe unlock on the CMP 170HX: 0.25 GB/s to 3.2 GB/s",
]
FIRM = {POSITIVE[0], POSITIVE[3], POSITIVE[5]}
CHATTER = {POSITIVE[2], POSITIVE[8]}

bad = 0
for t in POSITIVE:
    h = R.hbm_check(t)
    if not h or (t in FIRM and not h['firm']) or (t in CHATTER and h['firm']):
        bad += 1
        print('FAIL (should alert' + (', firm' if t in FIRM else ', chatter' if t in CHATTER else '') + '):', t[:80], h)
for t in NEGATIVE:
    if R.hbm_check(t):
        bad += 1
        print('FAIL (false alarm):', t[:80].replace(chr(10), ' '))
print(f'{len(POSITIVE) + len(NEGATIVE) - bad}/{len(POSITIVE) + len(NEGATIVE)} passed')
sys.exit(1 if bad else 0)
