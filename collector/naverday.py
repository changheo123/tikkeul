# 네이버 검색의 하루 횟수. 다른 수집 모듈을 불러오지 않아서 이어달리기 작업에서도 쓴다.
import datetime as dt

LIMIT = 20_000


def calls_today(state, today):
    """오늘(한국 날짜) 이미 저장된 호출 수. 날짜가 다르면 0."""
    q = (state or {}).get("naver") or {}
    if q.get("date") != today:
        return 0
    try:
        return max(0, int(q.get("calls") or 0))
    except (TypeError, ValueError):
        return 0


def day_done(state, today, limit=LIMIT):
    """오늘 저장분이 한도에 닿았으면 더 수집하지 않는다."""
    return calls_today(state, today) >= limit


def next_plan(state, now, limit=LIMIT, max_wait=18_000):
    """다음 수집을 요청할지. ('dispatch', 0) 지금, ('wait', 초) 자정까지 쉰 뒤, ('hold', 초) 오늘은 요청하지 않음.
    now는 한국 시간대여야 한다. max_wait보다 자정이 멀면 이 작업이 기다리지 못한다."""
    today = now.date().isoformat()
    if not day_done(state, today, limit):
        return "dispatch", 0
    midnight = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    wait = int((midnight - now).total_seconds()) + 30
    if wait > max_wait:
        return "hold", wait
    return "wait", wait


def main():
    import json
    from datetime import datetime, timedelta, timezone
    kst = timezone(timedelta(hours=9))
    try:
        state = json.load(open("data/state.json", encoding="utf-8"))
    except FileNotFoundError:
        state = {}
    mode, wait = next_plan(state, datetime.now(kst), max_wait=21_000)
    print(mode)
    print(wait)


if __name__ == "__main__":
    main()
