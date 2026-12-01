# B → C 실기 통신 실험 (2026-12-01)

카메라 노드 Pi B(`192.168.20.10`)가 판정 Pi C(`192.168.20.42`)로 보내는 UDP 보고를 C가 제대로 받는지,
그리고 사람 인식에 걸리는 시간이 얼마인지 확인한 실험이다. Pi A는 다른 실험 중이라 빼고, B·C 두 대만 썼다.

- 네트워크: 같은 공유기, 5 GHz(52번 채널), 신호 −45 / −47 dBm. **두 Pi 모두 Wi-Fi 절전 켜짐**
- 코드: main `b0e765a` + 카메라·직사각 입력은 `feature/camera-rect-input` (팀 PR #25)
- 모델: 팀 PR #23의 `yolo26n_640_v1_person_320.onnx`, `yolo26n_640_v1_person_256x640.onnx` (person 1클래스)
- 측정: C는 `psafe.tools.hub_probe`로 실행(받은 보고마다 CSV), 분석은 `psafe.tools.link_report`

## 결과

| 실행 | B 입력 / 모델 / 스레드 | 수신 | 유실 | RTT p50/p99 | 근거 나이 p50/p99 | B 처리 fps | C 최종 판정 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| dummy1 (3분) | 가짜 1280×720 / 320 / 4 | 5.01 Hz | 0 | 17.6 / 31.6 ms | 613 / 819 ms | 4.4 | **UNKNOWN (B_fault)** |
| dummy2 (2분) | 가짜 640×360 / 320 / 3 | 5.01 Hz | 0 | 17.5 / 79.7 ms | 276 / 343 ms | 8.2 | EMPTY |
| cam1 (3분) | NoIR 카메라 1280×960 / 256×640 / 3 | 5.00 Hz | 1 | 20.7 / 66.7 ms | 316 / 410 ms | 5.5 | EMPTY |

- **통신은 세 번 모두 정상**: 수신 간격 최대 282~398 ms(< 500 ms), 무응답·오래됨 판정 0회.
- dummy1 실패는 통신이 아니라 B 내부 문제: 1280×720 가짜 화면을 파이썬으로 그리는 부하가 4스레드 추론과 4코어를 다퉈
  추론이 102 → 215 ms로 늘고 프레임 나이가 500 ms를 넘었다(`stale_frame`, EXPERIMENTS E-08). 실제 카메라는 ISP가 그려서 이 부하가 없다.
- 가짜 화면과 실제 카메라는 **노드 몫(근거 나이)만 다르다**. 네트워크 몫(RTT)은 비슷하다.
  카메라 센서 → 프로그램 도착은 실측 약 25 ms(p95 26 ms), 30.1 fps.

## 인식 시간

- **빈 차 확인 (EMPTY)**: 실측 약 5.7초 = 사람 없음 3초·10장 (3.4 s) + C 재확인 10장 (2.2 s, 제한 3.0 s, 여유 0.8 s)
- **사람 등장 → C OCCUPIED**: 추정 보통 약 0.5초, 최악 약 0.9초 (사람 등장 장면은 아직 실측 안 함)
  - 추론할 프레임에 찍힘 ~0.1~0.2 s + 근거 나이 0.32~0.41 s(실측) + 전송 ~0.01~0.07 s + C 판정 주기 ~0.1~0.2 s
  - 신호등까지는 C → D 출력 경로 0.2~0.4 s가 더해져 1초 안쪽 예상 (D 미포함 실험)

## 남은 것

- 사람 등장 장면 실측 (두 Pi 시계 맞추기 또는 화면 녹화)
- Wi-Fi 절전 끈 상태로 30분 × 2회 (COMM_PROTOCOL M1)
- FPS 올리기: 256×640 모델 5.5 fps는 재확인 조건(3.5 fps 이상)을 넘지만 여유가 작다

## 파일

```
config/node_b_dummy1280.yaml   dummy1 (가짜 1280×720, 320 모델, 4스레드)
config/node_b_dummy640.yaml    dummy2 (가짜 640×360, 320 모델, 3스레드)
config/node_b_cam.yaml         cam1 (picamera2, 256×640 모델, 3스레드) — PR #25 필요
config/hub_c_b_only.yaml       C: 노드는 B만, 출력은 콘솔
check_model.py                 ONNX 입출력·클래스 확인 + 레포 검출기 추론 시간
results/<실행>/                <실행>_rtt.csv (hub_probe), <실행>_c.log, <실행>_b.log
```

재현 (레포 루트, 각 Pi의 venv):

```
C: PYTHONPATH=src python -m psafe.tools.hub_probe --csv logs/run.csv --config experiments/2026-12-01_b_c_link/config/hub_c_b_only.yaml > logs/run_c.log 2>&1
B: PYTHONPATH=src python -m psafe --config experiments/2026-12-01_b_c_link/config/node_b_cam.yaml
분석: python -m psafe.tools.link_report logs/run.csv logs/run_c.log --expect EMPTY
```
