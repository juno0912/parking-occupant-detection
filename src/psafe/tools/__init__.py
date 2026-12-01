"""개발·측정 도구 (docs/ARCHITECTURE.md §7.1). Pi에 배포하는 실행 경로는 이 패키지를 import하지 않는다.

    fake_hub.py   PC 화면 시험용 가짜 판정 Pi(C): 숫자 키 -> 실제 출력 FSM·상태 서버 -> web/screen
    fake_nodes.py 판정 규칙 시험: 숫자 키 -> 가짜 노드 A·B 보고 -> 실제 Aggregator -> 출력 FSM·상태 서버
    fake_states.py Pi C 대용 시험 서버: 숫자 키 -> 출력 상태 7종 -> Pi D (실기 종합 시험)
    sync_report.py Pi D 실행기 --timing 로그 -> 화면 대비 LED·음성 시차 표
    make_voice.py 안내 음성 wav 만들기 (TTS)
    commbench.py  보드 간 통신 방식 비교 측정 (UDP/TCP/HTTP/MQTT, EXP-012)
    hub_probe.py  실기: C 허브를 그대로 돌리며 받은 Report마다 CSV 기록 (왕복 시간·근거 나이)
    link_report.py 실기: hub_probe CSV + C 로그 -> 네트워크 몫/노드 몫 지연 요약, PASS/FAIL
"""
