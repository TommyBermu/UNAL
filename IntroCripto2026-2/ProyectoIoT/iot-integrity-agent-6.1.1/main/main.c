
#include <stdio.h>
#include <string.h>
#include <stdint.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_log.h"
#include "esp_err.h"
#include "nvs_flash.h"

#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_http_client.h"
#include "esp_idf_version.h"

#include "cJSON.h"

#include "secrets.h"

#ifndef ESP_IDF_COMMIT_HASH
#define ESP_IDF_COMMIT_HASH "unknown"
#endif

static const char *TAG = "IOT_AGENT";

static EventGroupHandle_t wifi_event_group;

#define WIFI_CONNECTED_BIT BIT0
#define WIFI_FAIL_BIT      BIT1

static int retry_count = 0;
#define MAX_RETRY 10


// --------------------------------------------------
// 1. Eventos Wi-Fi
// --------------------------------------------------

static void wifi_event_handler(
    void *arg,
    esp_event_base_t event_base,
    int32_t event_id,
    void *event_data
) {
    if (event_base == WIFI_EVENT &&
        event_id == WIFI_EVENT_STA_START) {

        esp_wifi_connect();

    } else if (event_base == WIFI_EVENT &&
               event_id == WIFI_EVENT_STA_DISCONNECTED) {

        if (retry_count < MAX_RETRY) {
            esp_wifi_connect();
            retry_count++;

            ESP_LOGI(TAG, "Reintentando conexion Wi-Fi...");
        } else {
            xEventGroupSetBits(
                wifi_event_group,
                WIFI_FAIL_BIT
            );
        }

    } else if (event_base == IP_EVENT &&
               event_id == IP_EVENT_STA_GOT_IP) {

        retry_count = 0;

        xEventGroupSetBits(
            wifi_event_group,
            WIFI_CONNECTED_BIT
        );

        ESP_LOGI(TAG, "Wi-Fi conectado");
    }
}


// --------------------------------------------------
// 2. Inicializar Wi-Fi
// --------------------------------------------------

static void wifi_init(void) {

    wifi_event_group = xEventGroupCreate();

    ESP_ERROR_CHECK(esp_netif_init());

    ESP_ERROR_CHECK(
        esp_event_loop_create_default()
    );

    esp_netif_create_default_wifi_sta();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();

    ESP_ERROR_CHECK(
        esp_wifi_init(&cfg)
    );

    ESP_ERROR_CHECK(
        esp_event_handler_register(
            WIFI_EVENT,
            ESP_EVENT_ANY_ID,
            &wifi_event_handler,
            NULL
        )
    );

    ESP_ERROR_CHECK(
        esp_event_handler_register(
            IP_EVENT,
            IP_EVENT_STA_GOT_IP,
            &wifi_event_handler,
            NULL
        )
    );

    wifi_config_t wifi_config = {
        .sta = {
            .ssid = WIFI_SSID,
            .password = WIFI_PASSWORD,
            .threshold.authmode = WIFI_AUTH_WPA2_PSK
        }
    };

    ESP_ERROR_CHECK(
        esp_wifi_set_mode(WIFI_MODE_STA)
    );

    ESP_ERROR_CHECK(
        esp_wifi_set_config(
            WIFI_IF_STA,
            &wifi_config
        )
    );

    ESP_ERROR_CHECK(
        esp_wifi_start()
    );

    EventBits_t bits = xEventGroupWaitBits(
        wifi_event_group,
        WIFI_CONNECTED_BIT | WIFI_FAIL_BIT,
        pdFALSE,
        pdFALSE,
        portMAX_DELAY
    );

    if (bits & WIFI_CONNECTED_BIT) {
        ESP_LOGI(TAG, "Conexion establecida");
    } else {
        ESP_LOGE(TAG, "No se pudo conectar al Wi-Fi");
    }
}


// --------------------------------------------------
// 3. Calcular SHA-256 del firmware
// --------------------------------------------------

static void get_firmware_hash(char *output) {

    uint8_t hash[32];

    const esp_partition_t *partition =
        esp_ota_get_running_partition();

    ESP_ERROR_CHECK(
        esp_partition_get_sha256(
            partition,
            hash
        )
    );

    for (int i = 0; i < 32; i++) {
        sprintf(
            output + (i * 2),
            "%02x",
            hash[i]
        );
    }

    output[64] = '\0';
}


// --------------------------------------------------
// 4. Enviar reporte al servidor
// --------------------------------------------------

static void send_report(void) {

    char firmware_hash[65];

    get_firmware_hash(firmware_hash);

    const char *idf_version = esp_get_idf_version();
    const char *idf_hash = ESP_IDF_COMMIT_HASH;

    ESP_LOGI(TAG, "ESP-IDF Version:    %s", idf_version);
    ESP_LOGI(TAG, "ESP-IDF Git Hash:   %s", idf_hash);
    ESP_LOGI(TAG, "Firmware SHA-256:   %s", firmware_hash);

    char json[512];

    snprintf(
        json,
        sizeof(json),
        "{"
            "\"device_id\":\"%s\","
            "\"firmware_version\":\"%s\","
            "\"sha256\":\"%s\","
            "\"firmware_sha256\":\"%s\""
        "}",
        DEVICE_ID,
        idf_version,
        idf_hash,
        firmware_hash
    );

    esp_http_client_config_t config = {
        .url = MANAGEMENT_URL,
        .method = HTTP_METHOD_POST,
        .timeout_ms = 10000
    };

    esp_http_client_handle_t client =
        esp_http_client_init(&config);

    esp_http_client_set_header(
        client,
        "Content-Type",
        "application/json"
    );

    esp_http_client_set_post_field(
        client,
        json,
        strlen(json)
    );

    esp_err_t err = esp_http_client_perform(client);

    if (err == ESP_OK) {

        int status =
            esp_http_client_get_status_code(client);

        ESP_LOGI(
            TAG,
            "Respuesta HTTP: %d",
            status
        );

    } else {

        ESP_LOGE(
            TAG,
            "Error enviando reporte: %s",
            esp_err_to_name(err)
        );
    }

    esp_http_client_cleanup(client);
}


// --------------------------------------------------
// 5. Programa principal
// --------------------------------------------------

void app_main(void) {

    esp_err_t ret = nvs_flash_init();

    if (ret == ESP_ERR_NVS_NO_FREE_PAGES ||
        ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {

        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }

    ESP_ERROR_CHECK(ret);

    wifi_init();

    while (1) {

        ESP_LOGI(TAG, "Generando reporte...");

        send_report();

        vTaskDelay(
            pdMS_TO_TICKS(60000)
        );
    }
}
