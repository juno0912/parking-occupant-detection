"""실기 통신 측정 도구: hub_probe(기록), link_report(요약·PASS/FAIL)."""

import csv
import datetime as dt
import io
import types

import pytest

from psafe.hub import runner
from psafe.tools import hub_probe, link_report

T0 = dt.datetime(2026, 12, 1, 10, 0, 0).timestamp()


def write_csv(path, n=300, period=0.2, skip=(), rtt=20.0, age=300.0, node="B", boot="b1"):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(hub_probe.COLUMNS)
        for i in range(n):
            if i in skip:
                continue
            w.writerow([f"{T0 + i * period:.4f}", node, boot, i, f"{rtt:.2f}", age, "CLEAR", 0, "clear"])


def clock(t):
    d = dt.datetime.fromtimestamp(t)
    return d.strftime("%H:%M:%S.") + f"{d.microsecond // 1000:03d}"


def write_log(path, events):
    with open(path, "w", encoding="utf-8") as f:
        for t, kind, reason in events:
            f.write(f"{clock(t)} INFO  heartbeat psafe.ui.console | [{kind:8s}] 문구 ({reason}) | B: 0명 | confirm=- t=1\n")
            f.write(f"{clock(t)} INFO  MainThread psafe.hub | status: {kind} ({reason}) | rx {{}}\n")   # 무시되는 줄


def run(argv, capsys):
    code = link_report.main([str(a) for a in argv])
    return code, capsys.readouterr().out


def test_clean_run_passes_with_expected_verdict(tmp_path, capsys):
    write_csv(tmp_path / "r.csv")
    write_log(tmp_path / "c.log", [(T0 - 1, "UNKNOWN", "B_timeout"), (T0 + 1, "CHECKING", "B_verifying"),
                                   (T0 + 6, "EMPTY", "confirmed"), (T0 + 61, "UNKNOWN", "B_timeout")])
    code, out = run([tmp_path / "r.csv", tmp_path / "c.log", "--expect", "EMPTY"], capsys)
    assert code == 0 and "=== [B] PASS" in out
    assert "유실 0" in out and "네트워크 몫" in out and "노드 몫" in out
    # 시작 전과 노드가 꺼진 뒤의 B_timeout은 이상 사유로 세지 않는다
    assert "이상 사유 없음" in out


def test_loss_counted_from_seq_gaps(tmp_path, capsys):
    write_csv(tmp_path / "r.csv", skip={10, 11, 50})
    code, out = run([tmp_path / "r.csv"], capsys)
    assert "유실 3 (연속 최대 2)" in out


def test_stale_during_run_fails(tmp_path, capsys):
    write_csv(tmp_path / "r.csv")
    write_log(tmp_path / "c.log", [(T0 + 6, "EMPTY", "confirmed"), (T0 + 20, "UNKNOWN", "B_stale"),
                                   (T0 + 21, "EMPTY", "confirmed")])
    code, out = run([tmp_path / "r.csv", tmp_path / "c.log"], capsys)
    assert code == 1 and "B_stale" in out


def test_wrong_final_verdict_fails(tmp_path, capsys):
    write_csv(tmp_path / "r.csv")
    write_log(tmp_path / "c.log", [(T0 + 6, "UNKNOWN", "B_fault")])
    code, out = run([tmp_path / "r.csv", tmp_path / "c.log", "--expect", "EMPTY"], capsys)
    assert code == 1 and "UNKNOWN (기대 EMPTY)" in out


def test_slow_rate_fails(tmp_path, capsys):
    write_csv(tmp_path / "r.csv", period=0.3)                       # 3.3 Hz
    code, out = run([tmp_path / "r.csv"], capsys)
    assert code == 1 and "수신 빈도 3.3" in out


def test_total_age_over_limit_is_reported(tmp_path, capsys):
    write_csv(tmp_path / "r.csv", age=990.0, rtt=30.0)
    _, out = run([tmp_path / "r.csv"], capsys)
    assert "합계 > 한도: 300회" in out


def test_expect_requires_log(tmp_path):
    write_csv(tmp_path / "r.csv")
    with pytest.raises(SystemExit):
        link_report.main([str(tmp_path / "r.csv"), "--expect", "EMPTY"])


def test_probe_records_each_report_without_changing_rtt(monkeypatch):
    calls = []

    def fake_transit(self, r, now):
        calls.append((r.seq, now))
        return None if r.seq == 0 else 0.0215

    monkeypatch.setattr(runner.Hub, "_transit", fake_transit)
    buf = io.StringIO()
    hub_probe._install(csv.writer(buf))
    rep = types.SimpleNamespace(node="B", boot="b1", seq=0, evidence_age_ms=None,
                                state=types.SimpleNamespace(value="INIT"), count=0, reason="no_decision_yet")
    assert runner.Hub._transit(None, rep, 1.0) is None              # 원래 반환값 그대로
    rep2 = types.SimpleNamespace(node="B", boot="b1", seq=1, evidence_age_ms=312,
                                 state="CLEAR", count=0, reason="clear")
    assert runner.Hub._transit(None, rep2, 1.2) == pytest.approx(0.0215)
    rows = list(csv.reader(io.StringIO(buf.getvalue())))
    assert [r[1:] for r in rows] == [["B", "b1", "0", "", "", "INIT", "0", "no_decision_yet"],
                                     ["B", "b1", "1", "21.50", "312", "CLEAR", "0", "clear"]]
    assert calls == [(0, 1.0), (1, 1.2)]
