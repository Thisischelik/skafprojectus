#include <WiFi.h>
#include <WiFiUdp.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <MFRC522.h>
#include <ESP32Servo.h>
const char* ssid = "";
const char* password = "";
const int locker_number = 1;
#define RST_PIN 4
#define SS_PIN 5
#define SERVO_PIN 13
WebServer server(80);
Servo myServo;
MFRC522 mfrc522(SS_PIN, RST_PIN);
bool isLockerOpen = false;
unsigned long lockerOpenTime = 0;
const unsigned long LOCKER_AUTO_CLOSE_TIME = 10000;
String lastScannedCard = "";
unsigned long lastScanTime = 0;
void setup() {
  Serial.begin(115200);
  Serial.println("\nЗапуск системы умного шкафа (ESP32 + Servo)...");
  SPI.begin();
  mfrc522.PCD_Init();
  Serial.println("RFID модуль инициализирован");
  myServo.setPeriodHertz(50);
  myServo.attach(SERVO_PIN, 500, 2400);
  myServo.write(0);
  Serial.print(" Подключение к WiFi: ");
  WiFi.begin(ssid, password);
  while (WiFi.status() != WL_CONNECTED) {
    delay(1000);
    Serial.print(".");
  }
  Serial.println("\nWiFi подключен! IP: " + WiFi.localIP().toString());
  setupWebServer();
  Serial.println("Система готова (Режим API-Server)!");
}
void setupWebServer() {
  server.on("/", HTTP_GET, []() {
    String html = "<h1>Smart Locker #" + String(locker_number) + " API</h1>";
    html += "<p>Status: " + String(isLockerOpen ? "OPEN" : "CLOSED") + "</p>";
    html += "<p>Uptime: " + String(millis() / 1000) + "s</p>";
    server.send(200, "text/html", html);
  });
  server.on("/api/data", HTTP_GET, []() {
    String json = "{";
    json += "\"locker_number\":" + String(locker_number) + ",";
    json += "\"status\":\"" + String(isLockerOpen ? "open" : "closed") + "\",";
    json += "\"last_card\":\"" + lastScannedCard + "\",";
    json += "\"uptime\":" + String(millis() / 1000) + ",";
    json += "\"rssi\":" + String(WiFi.RSSI());
    json += "}";
    server.send(200, "application/json", json);
    if (lastScannedCard != "") {
        Serial.println("Сервер забрал данные о карте: " + lastScannedCard);
        lastScannedCard = "";
    }
  });
  server.on("/open", HTTP_GET, []() {
    openLocker();
    server.send(200, "application/json", "{\"result\":\"ok\",\"action\":\"opened\"}");
  });
  server.on("/close", HTTP_GET, []() {
    closeLocker();
    server.send(200, "application/json", "{\"result\":\"ok\",\"action\":\"closed\"}");
  });
  server.begin();
  Serial.println("API Сервер запущен на порту 80");
}
void loop() {
  server.handleClient();
  if (isLockerOpen && (millis() - lockerOpenTime > LOCKER_AUTO_CLOSE_TIME)) {
    Serial.println("Время истекло. Автоматическое закрытие...");
    closeLocker();
  }
  checkRFID();
  delay(50);
}
void openLocker() {
  if (isLockerOpen) {
    return;
  }
  Serial.println(" Команда: ОТКРЫТЬ");
  myServo.write(90);
  isLockerOpen = true;
  lockerOpenTime = millis();
}
void closeLocker() {
  if (!isLockerOpen) {
    return;
  }
  Serial.println(" Команда: ЗАКРЫТЬ");
  myServo.write(0);
  isLockerOpen = false;
  lockerOpenTime = 0;
}
void checkRFID() {
  if (!mfrc522.PICC_IsNewCardPresent()) return;
  if (!mfrc522.PICC_ReadCardSerial()) return;
  String cardUID = "";
  for (byte i = 0; i < mfrc522.uid.size; i++) {
    cardUID += String(mfrc522.uid.uidByte[i] < 0x10 ? "0" : "");
    cardUID += String(mfrc522.uid.uidByte[i], HEX);
  }
  cardUID.toUpperCase();
  mfrc522.PICC_HaltA();
  lastScannedCard = cardUID;
  lastScanTime = millis();
  Serial.print("Считана карта UID: ");
  Serial.println(cardUID);
  Serial.println("Карта сохранена. Жду, когда сервер заберет её...");
}
