"""ONNX 모델의 입력·출력·클래스를 보여 주고, 레포 검출기로 CPU 추론 시간을 잰다 (2026-12-01 B·C 실험, Codex 작성).

    python check_model.py yoloModels/yolo26n_640_v1_person_256x640.onnx --repo ~/psafe --threads 3
"""

import argparse
import json
from pathlib import Path
import sys
from time import monotonic


# Match node_b_hw.yaml and the empty scene's default brightness/noise.
FRAME_SHAPE = (720, 1280, 3)
FRAME_COUNT = 20
DEFAULT_THREADS = 3


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def inspect_model(weights: Path, threads: int) -> dict[str, str]:
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    session = ort.InferenceSession(str(weights), options, providers=["CPUExecutionProvider"])
    inputs, outputs = session.get_inputs(), session.get_outputs()
    print(f"Model: {weights}")
    for tensor in inputs:
        print(f"Input:  {tensor.name} shape={tensor.shape} type={tensor.type}")
    for tensor in outputs:
        print(f"Output: {tensor.name} shape={tensor.shape} type={tensor.type}")
    metadata = session.get_modelmeta().custom_metadata_map
    print("ONNX custom metadata:")
    print(json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True))

    if len(inputs) != 1 or len(inputs[0].shape) != 4 or inputs[0].type != "tensor(float)":
        raise ValueError("the repo detector expects one float32 NCHW image input")
    batch, channels, height, width = inputs[0].shape
    if (isinstance(batch, int) and batch != 1) or (isinstance(channels, int) and channels != 3):
        raise ValueError("the repo detector feeds one image with three channels")
    # 직사각형 입력(예: 256x640)은 feature/camera-rect-input(PR #25) 이후 검출기가 지원한다
    if not outputs or len(outputs[0].shape) != 3:
        raise ValueError("the repo detector expects first output [1, 4 + classes, anchors]")
    return metadata


def benchmark(weights: Path, threads: int, input_size: int | None, metadata: dict[str, str]) -> None:
    import numpy as np

    from psafe.common.packets import FramePacket
    from psafe.node.detectors.yolo_common import names_from_metadata
    from psafe.node.detectors.yolo_onnx import YoloOnnxDetector

    detector = YoloOnnxDetector(weights=str(weights), threads=threads, input_size=input_size)
    try:
        detector.load()
        names_source = "ONNX names metadata" if names_from_metadata(metadata) else "repo's COCO80 fallback"
        print(f"Detector input (HxW or square edge): {detector.input_size}")
        print(f"Detector classes ({names_source}): {dict(enumerate(detector.names))}")
        detector.warmup()
        rng = np.random.default_rng(0)
        times_ms = []
        for seq in range(FRAME_COUNT):
            image = np.clip(90 + rng.normal(0, 2, FRAME_SHAPE), 0, 255).astype(np.uint8)
            packet = FramePacket(seq=seq, timestamp=monotonic(), source_id="dummy-bench", image=image)
            times_ms.append(detector.predict(packet).infer_ms)

        p50, p95 = np.percentile(times_ms, [50, 95])
        height, width, _ = FRAME_SHAPE
        print(f"CPU predict, {FRAME_COUNT} frames of {width}x{height} BGR, {threads} threads, after warmup")
        print(f"p50={p50:.2f} ms  p95={p95:.2f} ms (letterbox + ONNX + decode/NMS)")
    finally:
        detector.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path, help="path to the .onnx file")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="psafe repo root (default: current directory)")
    parser.add_argument("--input-size", type=positive_int, help="square model input edge for a dynamic ONNX export")
    parser.add_argument("--threads", type=positive_int, default=DEFAULT_THREADS, help="ONNX CPU threads (default: 3)")
    args = parser.parse_args()

    weights = args.weights.expanduser().resolve()
    src = args.repo.expanduser().resolve() / "src"
    if weights.suffix.lower() != ".onnx" or not weights.is_file():
        parser.error(f"expected an existing .onnx file: {weights}")
    if not (src / "psafe/node/detectors/yolo_onnx.py").is_file():
        parser.error(f"--repo must point to a psafe repository with src/psafe/node/detectors/yolo_onnx.py: {src.parent}")
    sys.path.insert(0, str(src))

    try:
        metadata = inspect_model(weights, args.threads)
        benchmark(weights, args.threads, args.input_size, metadata)
    except Exception as exc:
        sys.stdout.flush()
        print(f"Model check failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
