"""hub_probe CSV(+ C 콘솔 로그)로 "C가 노드 보고를 제대로 받는가"를 요약하고 PASS/FAIL을 낸다.

    python -m psafe.tools.link_report logs/run1.csv logs/run1_c.log [--expect EMPTY] [--node B]

지연을 두 부분으로 나눠 보여 준다.
    네트워크 몫 (rtt_ms)            영상 입력 종류와 무관. Wi-Fi·유선 비교는 이것만 본다
    노드 몫 (evidence_age_ms)        프레임 나이 + 추론 + 하트비트 대기. dummy와 실제 카메라에서 달라진다
    합계 (evidence_age + RTT)        C가 근거 나이 한도(max_evidence_age_ms, 기본 1000)와 비교하는 값의 상한

PASS 기준 (노드마다)
    1. 수신 빈도가 하트비트 주기(기본 200 ms -> 5 Hz)의 ±10% 안
    2. 정상 구간(첫 보고 + grace 초 ~ 마지막 보고)에 <노드>_timeout / _stale / _no_rtt, confirm_timeout 없음
       (C 로그를 줄 때만. 노드가 꺼진 뒤의 <노드>_timeout은 정상이라 세지 않는다)
    3. --expect를 주면 마지막 보고 시점의 C 판정이 그 값 (예: 빈 장면이면 EMPTY)
"""

import argparse
import csv
import datetime as dt
import re
import sys
from collections import Counter, defaultdict

BAD_SUFFIXES = ("_timeout", "_stale", "_no_rtt")
LOG_LINE = re.compile(r"^(\d\d):(\d\d):(\d\d)\.(\d{3}) .*psafe\.ui\.console \| \[(\w+) *\] [^(]*\(([^)]*)\)")


def pct(values: list[float], q: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q / 100 * (len(v) - 1))))]


def _num(x: str) -> float | None:
    return float(x) if x not in ("", "None") else None


def load_csv(path: str) -> dict[str, list[dict]]:
    by_node: dict[str, list[dict]] = defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r["t"] = float(r["wall_time"])
            r["seq"] = int(r["seq"])
            r["rtt"] = _num(r.get("rtt_ms", ""))
            r["age"] = _num(r.get("evidence_age_ms", ""))
            by_node[r["node"]].append(r)
    return by_node


def load_log(path: str, day: dt.date) -> list[tuple[float, str, str]]:
    """C 콘솔 로그의 판정 줄 -> (epoch 초, 판정, 사유). 로그 시각은 C의 현지 시각(시:분:초)."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = LOG_LINE.match(line)
            if not m:
                continue
            h, mi, s, ms, kind, reason = m.groups()
            t = dt.datetime.combine(day, dt.time(int(h), int(mi), int(s), int(ms) * 1000)).timestamp()
            out.append((t, kind, reason))
    return out


def summarize(rows: list[dict], period_ms: float) -> dict:
    t = [r["t"] for r in rows]
    seq = [r["seq"] for r in rows]
    gaps = [(b - a) * 1000 for a, b in zip(t, t[1:])]
    lost = [b - a - 1 for a, b in zip(seq, seq[1:]) if b - a > 1]   # boot가 바뀌면 seq가 다시 시작 -> 음수, 무시
    rtt = [r["rtt"] for r in rows if r["rtt"] is not None]
    age = [r["age"] for r in rows if r["age"] is not None]
    tot = [r["age"] + r["rtt"] for r in rows if r["age"] is not None and r["rtt"] is not None]
    dur = (t[-1] - t[0]) if len(t) > 1 else 0.0
    return {
        "count": len(rows), "duration_s": dur, "hz": (len(rows) - 1) / dur if dur else 0.0,
        "expected_hz": 1000 / period_ms, "lost": sum(lost), "max_lost_run": max(lost, default=0),
        "boots": len({r["boot"] for r in rows}), "gaps": gaps, "rtt": rtt, "age": age, "total": tot,
        "states": Counter(r["state"] for r in rows), "first_t": t[0], "last_t": t[-1],
    }


def fmt(name: str, v: list[float]) -> str:
    if not v:
        return f"  {name:42s} (값 없음)"
    return (f"  {name:42s} p50 {pct(v, 50):7.1f}  p99 {pct(v, 99):7.1f}  "
            f"p99.9 {pct(v, 99.9):7.1f}  max {max(v):7.1f} ms")


def report(csv_path: str, log_path: str | None, node: str | None, expect: str | None,
           period_ms: float, grace_s: float, age_limit_ms: float) -> bool:
    by_node = load_csv(csv_path)
    if node:
        by_node = {node: by_node.get(node, [])}
    ok_all = True
    for name, rows in sorted(by_node.items()):
        if len(rows) < 2:
            print(f"[{name}] 보고가 {len(rows)}개뿐이라 판단할 수 없음 -> FAIL")
            ok_all = False
            continue
        s = summarize(rows, period_ms)
        checks: list[tuple[bool, str]] = []
        lo, hi = s["expected_hz"] * 0.9, s["expected_hz"] * 1.1
        checks.append((lo <= s["hz"] <= hi, f"수신 빈도 {s['hz']:.2f} Hz (기준 {lo:.1f}~{hi:.1f})"))

        verdicts = []
        if log_path:
            day = dt.datetime.fromtimestamp(s["first_t"]).date()
            verdicts = load_log(log_path, day)
            start, end = s["first_t"] + grace_s, s["last_t"]
            bad = Counter(reason for t, _k, reason in verdicts if start < t <= end
                          and (reason == "confirm_timeout" or reason.endswith(BAD_SUFFIXES)))
            checks.append((not bad, f"정상 구간 이상 사유 {dict(bad) or '없음'}"))
            if expect:
                at_end = [k for t, k, _r in verdicts if t <= end + 0.3]
                last = at_end[-1] if at_end else None
                checks.append((last == expect, f"마지막 보고 시점 C 판정 {last} (기대 {expect})"))

        ok = all(c for c, _ in checks)
        ok_all &= ok
        print(f"=== [{name}] {'PASS' if ok else 'FAIL'} : {s['count']}개 / {s['duration_s']:.1f} s, "
              f"유실 {s['lost']} (연속 최대 {s['max_lost_run']}), 재시작(boot) {s['boots']}회")
        for c, text in checks:
            print(f"  [{'PASS' if c else 'FAIL'}] {text}")
        print(fmt("수신 간격", s["gaps"]))
        print(fmt("네트워크 몫: 왕복 시간 (RTT)", s["rtt"]))
        print(fmt("노드 몫: 근거 나이 (dummy/카메라에 따라 다름)", s["age"]))
        print(fmt(f"합계 (근거 나이 + RTT, 한도 {age_limit_ms:.0f})", s["total"]))
        over = sum(x > age_limit_ms for x in s["total"])
        gap_over = sum(g > 500 for g in s["gaps"])
        print(f"  수신 간격 > 500 ms: {gap_over}회, 합계 > 한도: {over}회, 노드 상태 {dict(s['states'])}")
        if verdicts:
            print(f"  C 판정 변화: {dict(Counter((k, r) for _t, k, r in verdicts))}")
    return ok_all


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m psafe.tools.link_report", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", help="hub_probe가 쓴 CSV")
    ap.add_argument("log", nargs="?", help="같은 실행의 C 콘솔 로그 (있으면 판정 사유까지 검사)")
    ap.add_argument("--node", help="이 노드만 (기본: CSV의 모든 노드)")
    ap.add_argument("--expect", help="마지막 보고 시점에 기대하는 C 판정 (예: EMPTY, OCCUPIED)")
    ap.add_argument("--period-ms", type=float, default=200, help="노드 하트비트 주기 (기본 200)")
    ap.add_argument("--grace-s", type=float, default=5.0, help="첫 보고 뒤 검사에서 뺄 시간 (기본 5초)")
    ap.add_argument("--age-limit-ms", type=float, default=1000, help="C의 max_evidence_age_ms (기본 1000)")
    a = ap.parse_args(argv)
    if a.expect and not a.log:
        ap.error("--expect needs the C log")
    ok = report(a.csv, a.log, a.node, a.expect, a.period_ms, a.grace_s, a.age_limit_ms)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
