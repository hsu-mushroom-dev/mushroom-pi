#!/bin/bash
# RTC 보정으로 시스템 시각이 바뀌어도 부팅 후 경과 시간은 계속 증가한다.
while read -r uptime _ < /proc/uptime; do
    if [[ -e /run/systemd/timesync/synchronized ]]; then
        exit 0
    fi
    (( ${uptime%%.*} < 45 )) || break
    if [[ $(timeout -k 1s 1s timedatectl show -p NTPSynchronized --value 2>/dev/null) == yes ]]; then
        exit 0
    fi
    sleep 1
done
echo "시각 동기화 미확인. 제어를 시작합니다. 초기 기록 시각을 확인하세요." >&2
exit 0
