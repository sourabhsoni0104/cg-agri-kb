"""LoRA or QLoRA adapter training.

Owned by the Model Lead. Deliberately separate from evaluation/, so that the
person training the adapter is not the person measuring it.

Hard rule enforced below: this script must never read data/eval/. The held out
set is not used for training and not used for early stopping either. Using it
to decide when to stop is a subtler form of the same contamination and would
make the reported comparison meaningless.

Backend: MLX (Apple Silicon). LoRA is applied to the 4 bit base, which is
QLoRA. The equivalent CUDA recipe is transformers + peft + bitsandbytes with
the same rank, alpha (scale x rank), target layers and data.

    python -m models.build_training_set
    python -m models.train_lora [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
import time

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
EVAL_DIR = (ROOT / "data" / "eval").resolve()


def assert_eval_untouched(cfg: dict) -> None:
    for key in ("train_file", "validation_file"):
        p = cfg.get("data", {}).get(key)
        if not p:
            continue
        if EVAL_DIR in (ROOT / p).resolve().parents or (ROOT / p).resolve() == EVAL_DIR:
            raise SystemExit(
                f"REFUSED: {key} points inside data/eval/. The held out set is "
                "never used for training or early stopping."
            )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="models/configs/lora_default.yaml")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config))
    assert_eval_untouched(cfg)

    print(f"base model : {cfg['base_model']}")
    print(f"output     : {cfg['output_dir']}")
    print(f"train file : {cfg['data']['train_file']}")
    print("quantised  : 4 bit base (QLoRA)")
    print("eval set   : not read (enforced)")

    if args.dry_run:
        print("dry run complete")
        return

    if not cfg["base_model"]:
        raise SystemExit(
            "base_model is not set. Confirm the model licence permits fine "
            "tuning and adapter redistribution before training."
        )

    # mlx-lm wants a directory holding train.jsonl and valid.jsonl.
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="lora_data_"))
    for key, name in (("train_file", "train.jsonl"), ("validation_file", "valid.jsonl")):
        (tmp / name).symlink_to((ROOT / cfg["data"][key]).resolve())

    out = ROOT / cfg["output_dir"]
    out.mkdir(parents=True, exist_ok=True)
    t, lo = cfg["training"], cfg["lora"]
    mlx_cfg = {
        "model": cfg["base_model"], "train": True, "data": str(tmp),
        "fine_tune_type": lo["fine_tune_type"], "num_layers": lo["num_layers"],
        "lora_parameters": {"rank": lo["rank"], "scale": lo["scale"], "dropout": lo["dropout"]},
        "batch_size": t["batch_size"], "iters": t["iters"], "learning_rate": t["learning_rate"],
        "max_seq_length": t["max_seq_length"], "steps_per_report": t["steps_per_report"],
        "steps_per_eval": t["steps_per_eval"], "save_every": t["save_every"],
        "mask_prompt": t["mask_prompt"], "grad_checkpoint": t["grad_checkpoint"],
        "seed": t["seed"], "adapter_path": str(out),
    }
    cfg_path = tmp / "mlx_lora.yaml"
    cfg_path.write_text(yaml.safe_dump(mlx_cfg))
    t0 = time.time()
    log = out / "train_log.txt"
    with open(log, "w") as fh:
        proc = subprocess.run([sys.executable, "-m", "mlx_lm", "lora", "-c", str(cfg_path)],
                              stdout=fh, stderr=subprocess.STDOUT, cwd=ROOT)
    if proc.returncode != 0:
        print(log.read_text()[-3000:])
        raise SystemExit(f"training failed, see {log}")
    meta = {"base_model": cfg["base_model"], "config": mlx_cfg,
            "train_examples": sum(1 for _ in open(ROOT / cfg["data"]["train_file"])),
            "valid_examples": sum(1 for _ in open(ROOT / cfg["data"]["validation_file"])),
            "seconds": round(time.time() - t0, 1)}
    (out / "training_meta.json").write_text(json.dumps(meta, indent=2))
    print(log.read_text()[-1500:])
    print(f"adapter written to {out} in {meta['seconds']} s")


if __name__ == "__main__":
    main()
