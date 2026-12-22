"""
Tapo 플러그(P110)을 통해 가습기 전원 제어
.env에서 IP/비밀번호/계정 읽어옴

플러그에 연결할 수 없어도 예외를 밖으로 던지지 않는다.
나머지 제어(센서, 환기팬, LED)는 계속 동작하고, 일정 간격으로 다시 연결한다.
"""

import asyncio
import os
import time
from dotenv import load_dotenv
from tapo import ApiClient

load_dotenv()

TIMEOUT_SEC = 5     # 플러그 응답을 기다리는 최대 시간 (제어 주기 6초보다 짧게)
RETRY_SEC   = 60    # 연결 실패 후 다시 시도하는 간격
CHECK_SEC   = 30    # 실제 전원 상태 조회 간격

class TapoHumidifier:
    #.env에서 계정 정보 읽어오기
    def __init__(self):
        self._email      = os.getenv("TAPO_EMAIL")
        self._password   = os.getenv("TAPO_PASSWORD")
        self._ip         = os.getenv("DEVICE_IP")
        self._device     = None
        self._is_on      = False
        self._may_be_on  = False
        self._next_check = 0.0
        self._next_retry = 0.0

    #플러그에 연결되어 있는지
    @property
    def available(self) -> bool:
        return self._device is not None

    #플러그가 실제로 켜져 있는지 (연결이 끊기면 False)
    @property
    def is_on(self) -> bool:
        return self.available and self._is_on

    #연결 실패 처리: 잠시 뒤 다시 시도
    def _lost(self, error: Exception) -> None:
        self._may_be_on  = self._may_be_on or self._is_on
        self._device     = None
        self._is_on      = False
        self._next_retry = time.monotonic() + RETRY_SEC
        print(f"[TapoHumidifier] 플러그 연결 실패 ({type(error).__name__}), {RETRY_SEC}초 뒤 재시도")

    async def _connect(self):
        client = ApiClient(self._email, self._password)
        device = await client.p110(self._ip)
        self._may_be_on = True
        await device.off()
        return device

    #Tapo API 초기화 및 연결. 성공하면 True
    async def setup(self) -> bool:
        try:
            self._device = await asyncio.wait_for(self._connect(), TIMEOUT_SEC)
        except Exception as e:
            self._lost(e)
            return False
        self._is_on = False
        self._may_be_on = False
        self._next_check = time.monotonic() + CHECK_SEC
        print("tapo 초기화")
        return True

    #플러그 ON/OFF. 상태가 바뀔 때만 명령을 보낸다
    async def apply(self, should_on: bool) -> None:
        if not self.available:
            if time.monotonic() < self._next_retry or not await self.setup():
                return
        try:
            if should_on == self._is_on:
                if time.monotonic() < self._next_check:
                    return
                info = await asyncio.wait_for(self._device.get_device_info(), TIMEOUT_SEC)
                self._is_on = info.device_on
                self._next_check = time.monotonic() + CHECK_SEC
                if should_on == self._is_on:
                    return
            # 응답이 없어도 켜기 명령이 전달됐을 수 있다.
            self._may_be_on = True
            command = self._device.on() if should_on else self._device.off()
            await asyncio.wait_for(command, TIMEOUT_SEC)
        except Exception as e:
            self._lost(e)
            return
        self._is_on = should_on
        self._may_be_on = False
        self._next_check = time.monotonic() + CHECK_SEC
        print("가습기 ON" if should_on else "가습기 OFF")

    async def cleanup(self):
        if self.is_on:
            await self.apply(False)
        # 재시도 간격을 무시하고 재연결과 끄기를 한 번에 시도한다.
        if self._may_be_on and not await self.setup():
            print("[TapoHumidifier] 끄기 실패: 가습기가 켜져 있을 수 있습니다.")
            return
        print("[TapoHumidifier] 정리 완료")
