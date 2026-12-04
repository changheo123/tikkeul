# 네이버 검색의 하루 횟수. 다른 수집 모듈을 불러오지 않아서 이어달리기 작업에서도 쓴다.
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


def next_plan(state, now, limit=LIMIT, max_wait=21_000):
    """이어달리기는 한도와 상관없이 다음 실행을 요청한다. ('dispatch', 0).
    한도에 닿은 날의 수집은 그 실행이 저장된 횟수를 보고 건너뛴다. 사슬을 끊지 않는다.
    max_wait는 예전 자정 대기 한도다. 더 이상 요청을 막지 않는다."""
    return "dispatch", 0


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
