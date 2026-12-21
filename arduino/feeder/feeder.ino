
#include <ESP8266WiFi.h>
#include <PubSubClient.h>

// ================= WIFI CONFIGURATION =================
const char* WIFI_SSID = "ChanChojii_2.4";          // edit only this
const char* WIFI_PASSWORD = "SeanEli050420!"; // edit only this

// ================= RABBITMQ CONFIGURATION =================
const char* MQTT_SERVER = "192.168.100.7";   // Server IP address: edit only this
const int MQTT_PORT = 1883;

const char* MQTT_USERNAME = "rabbitmq";
const char* MQTT_PASSWORD = "rabbitmq";
const char* MQTT_COMMAND_TOPIC = "crab/feeder/command";
const char* MQTT_STATUS_TOPIC = "crab/feeder/status";

// ================= OBJECTS =================

WiFiClient espClient;
PubSubClient mqttClient(espClient);

String feederStatus[25];

// ================= LED CONFIGURATION =================
#define LED_PIN LED_BUILTIN

const unsigned long PUBLISH_INTERVAL = 2000;
unsigned long previousMillis = 0;

// ================= LED FUNCTIONS =================

void LedBlinking(unsigned long interval = 500) {
    digitalWrite(LED_PIN, HIGH);
    delay(interval);

    digitalWrite(LED_PIN, LOW);
    delay(interval);
}


// ================= 1. WIFI CONNECTION =================
void connectWifi() {
    Serial.print("Connecting to WiFi");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    while (WiFi.status() != WL_CONNECTED) {
        LedBlinking();
        Serial.print(".");
    }
    digitalWrite(LED_PIN, LOW);
    Serial.println("\nWiFi connected");
}

// NOTE!: DONT EDIT THIS
// ================= 2. RABBITMQ CONNECTION =================
void connectRabbitMQ() {
    while (!mqttClient.connected()) {
        Serial.println("Connecting to RabbitMQ...");

        if (mqttClient.connect(
            "NODEMCU_CRAB_FEEDER", 
            MQTT_USERNAME, 
            MQTT_PASSWORD
        )) {
            Serial.println("RabbitMQ Connected!");
            if (mqttClient.subscribe(MQTT_COMMAND_TOPIC)) {
                Serial.println("SUBSCRIPTION SUCCESSFUL!");
            } else {
                Serial.println("SUBSCRIPTION FAILED!");
            }
            digitalWrite(LED_PIN, HIGH);
        } else {
            Serial.println("RabbitMQ connection failed");
            LedBlinking(1000);
        }
    }
}

void rabbitMQSending(String command, String feeder, String status) {
    char payload[100];

    snprintf(
        payload,
        sizeof(payload),
        "{\"command\":\"%s\",\"feeder\":\"%s\",\"status\":\"%s\"}",
        command.c_str(),
        feeder.c_str(),
        status.c_str()
    );
    if (mqttClient.publish(MQTT_STATUS_TOPIC, payload)) {
        Serial.println("RabbitMQ: Message Sent!");
    } else {
        Serial.println("RabbitMQ: Publish Failed!");
    }
}

void rabbitMQReceiving(char* topic, byte* payload, unsigned int length) {

    Serial.println("\n========== MQTT RECEIVED ==========");

    Serial.print("Topic: ");
    Serial.println(topic);

    Serial.print("Message: ");

    String message;

    for (unsigned int i = 0; i < length; i++) {
        message += (char)payload[i];
    }

    Serial.println(message);
    Serial.println("===================================");

    if (length == 0) return;

    processCommand(message);
}

void rabbitMQTTCallback(char* topic, byte* payload, unsigned int length) {
    Serial.println("MQTT message received! : ");
    rabbitMQReceiving(topic, payload, length);
}

// ================= FEEDER FUNCTIONS =================

uint32_t getFeederIndex(String command) {

    command.trim();
    command.toUpperCase();

    uint32_t mask = 0;

    if (command == "ALL") return 0x1FFFFFF; // 25 feeders

    if (command.length() == 2 &&
        command[0] >= 'A' && command[0] <= 'E' &&
        command[1] >= '1' && command[1] <= '5') {

        int index = (command[0] - 'A') * 5 + (command[1] - '1');
        return (1UL << index);
    }

    for (char c : command) {

        if (c < 'A' || c > 'E') return 0;

        int start = (c - 'A') * 5;

        for (int i = 0; i < 5; i++) {
            mask |= (1UL << (start + i));
        }
    }

    return mask;
}

void feed(uint32_t index, String skipped = "") {

    skipped.toUpperCase();

    for (int i = 0; i < 25; i++) {

        if (!(index & (1UL << i))) continue;

        String feeder = String((char)('A' + i / 5)) + String(i % 5 + 1);

        if (("," + skipped + ",").indexOf("," + feeder + ",") >= 0) {
            Serial.printf("[SKIP] %s skipped.\n", feeder.c_str());
            continue;
        }

        feederStatus[i] = "completed";

        digitalWrite(LED_PIN, LOW);
        delay(500);
        digitalWrite(LED_PIN, HIGH);
        delay(500);

        Serial.printf("[FEEDER] %s has been fed.\n", feeder.c_str());

        rabbitMQSending("FEED", feeder, "COMPLETED");
    }
}

//NOTE!: DONT EDIT THIS
// ================= MQTT COMMAND FORMAT =================
// Individual feeder: "A1", "B3", "C5", etc.
// Group feeders:     "A", "B", "C", "D", "E"
// Multiple groups:   "ABCE"
// All feeders:       "ALL"
//
// Exclude feeders using "!":
// "ALL!A3"           -> All feeders except A3.
// "ALL!A3,B2"        -> All feeders except A3 and B2.
// "ABCE!A3"          -> Groups A, B, C, E except A3.
// "A!A3"             -> Group A except A3.
//
// NOTE: Separate the target and skipped feeders using "!".
//       Separate multiple skipped feeders using commas.
void processCommand(String command) {

    command.trim();
    command.toUpperCase();

    int separator = command.indexOf('!');

    String target = separator == -1
                    ? command
                    : command.substring(0, separator);

    String skipped = separator == -1
                     ? ""
                     : command.substring(separator + 1);
    skipped.replace("!", ",");
    
    uint32_t index = getFeederIndex(target);

    if (index == 0) {
        rabbitMQSending(command, "", "INVALID_COMMAND");
        Serial.println("[ERROR] Invalid command.");
        return;
    }

    feed(index, skipped);
}

// ================= SETUP =================
void setup() {
    Serial.begin(115200);

    pinMode(LED_PIN, OUTPUT);
    digitalWrite(LED_PIN, LOW); // Initially OFF

    Serial.println();
    Serial.println("================================");
    Serial.println("          CRAB FEEDER  ");
    Serial.println("================================");

    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    mqttClient.setCallback(rabbitMQTTCallback);

    connectWifi();
    connectRabbitMQ();
}

// ================= LOOP =================

void loop() {

    // Check WiFi connection
    if (WiFi.status() != WL_CONNECTED) {
        connectWifi();
    }

    // Check RabbitMQ connection
    if (!mqttClient.connected()) {
        connectRabbitMQ();
    }

    mqttClient.loop();

    // Heartbeat every 2 seconds, so the app knows the feeder is connected
    unsigned long currentMillis = millis();

    if (currentMillis - previousMillis >= PUBLISH_INTERVAL) {
        previousMillis = currentMillis;
        rabbitMQSending("PING", "", "ONLINE");
    }
}