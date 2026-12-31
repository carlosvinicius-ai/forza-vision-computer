"""Reproducible benchmark comparing Baseline vs Multi-Stage OpenCVRaceDetector."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from src.core.config import load_experiment_config
from src.models.detectors import OpenCVRaceDetector
from src.persistence import DatabaseManager, ExperimentRunRepository

EXCLUDED_NON_LEADERBOARD = {"race_20261222_212558_fora_da_trilha.jpg"}


def _build_synthetic_negatives(sample_pos_path: Path | None) -> list[tuple[str, np.ndarray]]:
    negs: list[tuple[str, np.ndarray]] = []
    # Dark transition screens, bright flashes, noisy HUD-like frames
    negs.append(("synth_black", np.zeros((1080, 1920, 3), dtype=np.uint8)))
    negs.append(("synth_gray", np.full((1080, 1920, 3), 120, dtype=np.uint8)))
    negs.append(("synth_white", np.full((1080, 1920, 3), 240, dtype=np.uint8)))
    negs.append(("synth_green_noise", np.full((1080, 1920, 3), (40, 180, 90), dtype=np.uint8)))

    if sample_pos_path and sample_pos_path.exists():
        img = cv2.imread(str(sample_pos_path))
        if img is not None:
            # Lower half of real screen (no header bar)
            h, w = img.shape[:2]
            lower = img[int(h * 0.45) :, :].copy()
            negs.append(("synth_lower_half", cv2.resize(lower, (w, h))))
            # Heavily blurred transition
            negs.append(("synth_motion_blur", cv2.GaussianBlur(img, (51, 51), 0)))
            # Grayscale-desaturated pause overlay (removes chartreuse header)
            gray3 = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            negs.append(("synth_desaturated_pause", gray3))
            # Darkened loading screen fade
            negs.append(("synth_fade_out", (img * 0.18).astype(np.uint8)))
    return negs


def evaluate_detector(
    detector: OpenCVRaceDetector,
    positives: list[tuple[str, np.ndarray]],
    negatives: list[tuple[str, np.ndarray]],
    apply_structural_gate: bool,
) -> dict[str, Any]:
    tp = fp = tn = fn = 0
    latencies_ms: list[float] = []
    fn_names: list[str] = []
    fp_names: list[str] = []

    for label, frames, is_pos in (("pos", positives, True), ("neg", negatives, False)):
        for name, frame in frames:
            t0 = time.perf_counter()
            detected, _, max_loc, t_shape = detector.detect_by_template(frame)
            if detected and apply_structural_gate and max_loc is not None and t_shape is not None:
                anchor = (max_loc[0], max_loc[1], t_shape[1], t_shape[0])
                ok, _ = detector.verify_structure(frame, anchor)
                detected = ok
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            if is_pos:
                if detected:
                    tp += 1
                else:
                    fn += 1
                    fn_names.append(name)
            else:
                if detected:
                    fp += 1
                    fp_names.append(name)
                else:
                    tn += 1

    total = max(1, tp + tn + fp + fn)
    accuracy = (tp + tn) / total
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    reward_score = tp * detector.reward_points - fp * detector.penalty_points
    avg_ms = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0

    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "fpr": round(fpr, 4),
        "reward_score": round(reward_score, 2),
        "avg_latency_ms": round(avg_ms, 2),
        "fn_names": fn_names,
        "fp_names": fp_names,
    }


def run_benchmark(workspace_root: str | Path = ".", record_to_sim_db: bool = True) -> dict[str, Any]:
    root = Path(workspace_root)
    cfg = load_experiment_config(root / "configs" / "forza_telemetry.json")

    positives: list[tuple[str, np.ndarray]] = []
    for rel_dir in ("images/final_race", "images/captures/live"):
        folder = root / rel_dir
        if not folder.exists():
            continue
        for p in sorted(folder.iterdir()):
            if p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                continue
            if p.name in EXCLUDED_NON_LEADERBOARD:
                continue
            img = cv2.imread(str(p))
            if img is not None:
                positives.append((p.name, img))

    negatives: list[tuple[str, np.ndarray]] = []
    for rel_dir in ("images/tracks", "images/negatives"):
        folder = root / rel_dir
        if not folder.exists():
            continue
        for p in sorted(folder.iterdir()):
            if p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                continue
            img = cv2.imread(str(p))
            if img is not None:
                negatives.append((p.name, img))
    negatives.extend(_build_synthetic_negatives(root / str(cfg.get("template_path", ""))))

    baseline = OpenCVRaceDetector(
        template_path=root / str(cfg["template_path"]),
        threshold=float(cfg.get("detection_threshold", 0.55)),
        structural_verification=False,
        use_spatial_roi=False,
    )
    multi = OpenCVRaceDetector(
        template_path=root / str(cfg["template_path"]),
        threshold=float(cfg.get("detection_threshold", 0.55)),
        extra_template_paths=[root / p for p in cfg.get("extra_template_paths", [])],
        structural_verification=True,
        header_lime_min_ratio=float(cfg.get("detector_header_lime_min_ratio", 0.35)),
        use_spatial_roi=True,
    )

    res_base = evaluate_detector(baseline, positives, negatives, apply_structural_gate=False)
    res_multi = evaluate_detector(multi, positives, negatives, apply_structural_gate=True)

    if record_to_sim_db:
        sim_db = DatabaseManager(root / cfg["simulation"]["db_path"])
        sim_db.initialize()
        runs = ExperimentRunRepository(sim_db)
        run_id = runs.start_run(
            experiment_name="detector_benchmark",
            mode="simulation",
            model_name="multi_template+roi_gate+hsv_structure",
            config={"positives": len(positives), "negatives": len(negatives), "threshold": cfg.get("detection_threshold", 0.55)},
            notes="Baseline vs Multi-Stage detector benchmark",
        )
        for k in ("accuracy", "precision", "recall", "f1_score", "fpr", "reward_score", "avg_latency_ms"):
            runs.record_metric(run_id, f"baseline_{k}", float(res_base[k]))
            runs.record_metric(run_id, f"multistage_{k}", float(res_multi[k]))
        runs.finish_run(run_id, status="completed", duration_seconds=0.0)
        sim_db.close()

    return {
        "positives": len(positives),
        "negatives": len(negatives),
        "baseline": res_base,
        "multistage": res_multi,
    }


if __name__ == "__main__":
    summary = run_benchmark()
    print(f"=== DETECTOR BENCHMARK ({summary['positives']} positivos vs {summary['negatives']} negativos) ===")
    for label in ("baseline", "multistage"):
        r = summary[label]
        print(
            f"  [{label.upper():10s}] TP={r['tp']} FP={r['fp']} TN={r['tn']} FN={r['fn']} | "
            f"Acc={r['accuracy']:.3f} P={r['precision']:.3f} R={r['recall']:.3f} F1={r['f1_score']:.3f} "
            f"FPR={r['fpr']:.3f} Score={r['reward_score']:+.1f} Latency={r['avg_latency_ms']:.1f}ms"
        )
        if r["fp_names"]:
            print(f"    FP samples: {r['fp_names'][:5]}")
        if r["fn_names"]:
            print(f"    FN samples: {r['fn_names'][:5]}")
