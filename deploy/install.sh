#!/bin/bash
set -euo pipefail

fail() {
    echo "$*" >&2
    exit 1
}

(( EUID == 0 )) || fail "root로 실행하세요."
if (( $# > 1 )) || { (( $# == 1 )) && [[ $1 != --start ]]; }; then
    fail "사용법: sudo bash deploy/install.sh [--start]"
fi

base=/home/pi/mushroom
python=/home/pi/smartfarm/bin/python
units=(mushroom.service mushroom-api.service)
[[ -f $python && -x $python ]] || fail "Python 실행 파일 확인 필요: $python"
cd "$base" || fail "설치 경로 확인 필요: $base"
for file in controller.py app_server.py deploy/wait-for-clock.sh "${units[@]/#/deploy/}"; do
    [[ -f $file && -r $file ]] || fail "파일 확인 필요: $base/$file"
done

# 최초 설치 시 유닛이 없어도 수동 실행 여부는 확인한다.
controller_pid=$(systemctl show -p MainPID --value mushroom.service 2>/dev/null || true)
api_pid=$(systemctl show -p MainPID --value mushroom-api.service 2>/dev/null || true)
for cmdline in /proc/[0-9]*/cmdline; do
    pid=${cmdline#/proc/}
    pid=${pid%/cmdline}
    mapfile -d '' -t args 2>/dev/null < "$cmdline" || continue
    (( ${#args[@]} )) || continue
    case ${args[0]##*/} in
        python*|pypy*) ;;
        *) continue ;;
    esac
    for arg in "${args[@]:1}"; do
        case ${arg##*/} in
            controller.py) [[ $pid != "$controller_pid" ]] || break ;;
            app_server.py) [[ $pid != "$api_pid" ]] || break ;;
            *) continue ;;
        esac
        fail "$arg 수동 실행 감지 (PID $pid). 기존 프로세스는 유지하고 설치를 중단합니다."
    done
done

for unit in "${units[@]}"; do
    install -m 0644 "deploy/$unit" "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable "${units[@]}"
if [[ ${1:-} == --start ]]; then
    systemctl start "${units[@]}"
fi
