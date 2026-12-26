RELAY_ACTIVE_LOW = True

class PinConfig:
   DHT11_DATA = 17
   CDS_DO = 27

   FAN = 6
   LED = 18


class CdSConfig:
   RAW_MIN = 0
   RAW_MAX = 1023
   LUX_MIN = 0.0
   LUX_MAX = 1000.0

class CO2Config:
    CO2_PORT = "/dev/ttyAMA0"

TEMP_DANGER_MARGIN = 3
HUMI_DANGER_MARGIN = 10
# MH-Z14A 오차 ±(50ppm + 측정값의 5%)가 1500ppm에서 ±125ppm이므로 한쪽 오차보다 넓게 둔다.
FAN_HYSTERESIS_PPM = 150
FAN_MIN_INTERVAL_SECONDS = 60
FAN_FAILURE_INTERVAL_SECONDS = 60

# 재배 칸 안 버섯 영역 (x, y, width, height), 사진 크기 대비 비율
AREA_ROI = None
AREA_HSV_LOW = (0, 0, 150)
AREA_HSV_HIGH = (179, 100, 255)
HARVEST_DAY = 13  # 멘토 미확인
HARVEST_MARGIN_DAYS = 2  # 멘토 미확인

MUSHROOM_PROFILES = {
   "느타리":{
      "발생":{
         "temp_min":21.0, "temp_max":23.0,"temp_target":22, 
         "humi_min":90.0, "humi_max":95.0,
         "co2_max":1200, "co2_danger":2000,
         "lux_mode":"flash10",
      },
      
      "생육":{
         "temp_min":16.0, "temp_max":21.0,"temp_target":18,
         "humi_min":85.0, "humi_max":95.0,
         "co2_max": 1500, "co2_danger": 2500,
         "lux_mode":"flash20",
      },
      "수확":{
         "temp_min": 14.0, "temp_max": 16.0,
            "humi_min": 65.0, "humi_max": 73.0,
            "co2_max": 1100, "co2_danger": 1100,
            "lux_mode": "off",
      }
   }
}

class LoopConfig:
   SENSOR_INTERVAL = 5
   CAMERA_INTERVAL = 300
   MAX_DHT_ERRORS = 5

class CameraConfig:
   SAVE_DIR = "captures"
   RESOLUTION = (1280,720)
   JPEG_QUALITY = 85

class LogConfig:
   CSV_PATH = "log/smartfarm_log.csv"


