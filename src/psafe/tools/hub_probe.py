"""판정 Pi(C)를 그대로 실행하면서, 받은 Report마다 한 줄씩 CSV로 남긴다 (실기 통신 측정용).

팀 코드는 바꾸지 않는다. Hub._transit(왕복 시간 계산)을 감싸서 기록만 하고, 나머지는
`python -m psafe`와 똑같이 돈다.

    PYTHONPATH=src python -m psafe.tools.hub_probe --csv logs/run1.csv --config config/hub_c.yaml
    python -m psafe.tools.link_report logs/run1.csv logs/run1_c.log      # 결과 요약 + PASS/FAIL

CSV 열: wall_time, node, boot, seq, rtt_ms, evidence_age_ms, state, count, reason
    rtt_ms           C가 잰 왕복 시간 = 네트워크 몫 (영상 입력 종류와 무관). 아직 모르면 빈칸
    evidence_age_ms  노드가 잰 근거 나이 = 노드 몫 (프레임 나이 + 추론 + 하트비트 대기).
                     가짜 화면(dummy)과 실제 카메라에서 달라지는 부분
timeout·kill(SIGTERM)으로 끝나도 줄 단위로 바로 써 두므로 잘리지 않는다.
"""

import argparse
import csv
import signal
import sys
import time

COLUMNS = ["wall_time", "node", "boot", "seq", "rtt_ms", "evidence_age_ms", "state", "count", "reason"]


def _install(writer) -> None:
    from psafe.hub import runner

    orig = runner.Hub._transit

    def _transit(self, r, now):
        rtt = orig(self, r, now)
        state = getattr(r.state, "value", r.state)
        writer.writerow([f"{time.time():.4f}", r.node, r.boot, r.seq,
                         "" if rtt is None else f"{rtt * 1000:.2f}",
                         "" if r.evidence_age_ms is None else r.evidence_age_ms,
                         state, r.count, r.reason])
        return rtt

    runner.Hub._transit = _transit


def _on_term(*_args) -> None:
    raise KeyboardInterrupt   # psafe의 정상 종료 경로(Ctrl+C와 같음)를 탄다


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m psafe.tools.hub_probe",
                                 description="C 허브를 실행하면서 받은 Report를 CSV로 기록한다. "
                                             "--csv 뒤의 나머지 인자는 python -m psafe에 그대로 넘긴다.")
    ap.add_argument("--csv", required=True, help="기록할 CSV 경로")
    args, rest = ap.parse_known_args(argv)

    from psafe import __main__ as entry

    signal.signal(signal.SIGTERM, _on_term)
    with open(args.csv, "w", newline="", buffering=1, encoding="utf-8") as f:   # buffering=1: 줄마다 기록
        w = csv.writer(f)
        w.writerow(COLUMNS)
        _install(w)
        return entry.main(rest)


if __name__ == "__main__":
    sys.exit(main())
