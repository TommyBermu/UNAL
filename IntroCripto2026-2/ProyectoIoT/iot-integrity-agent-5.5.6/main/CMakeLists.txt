idf_component_register(
    SRCS "main.c"
    INCLUDE_DIRS "."
    REQUIRES
        esp_wifi
        esp_event
        esp_netif
        nvs_flash
        esp_http_client
        app_update
        spi_flash
        json
)

# Extraer automáticamente el Commit Hash oficial de ESP-IDF (igual al de GitHub)
set(_ESP_IDF_DIR "$ENV{IDF_PATH}")
if(NOT _ESP_IDF_DIR AND DEFINED IDF_PATH)
    set(_ESP_IDF_DIR "${IDF_PATH}")
endif()

execute_process(
    COMMAND git -c "safe.directory=*" -C "${_ESP_IDF_DIR}" rev-parse HEAD
    OUTPUT_VARIABLE ESP_IDF_COMMIT_HASH
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_QUIET
)

if(NOT ESP_IDF_COMMIT_HASH)
    if(DEFINED IDF_VER AND IDF_VER)
        string(SHA256 ESP_IDF_COMMIT_HASH "${IDF_VER}")
        message(WARNING "No se encontró repositorio .git en ${_ESP_IDF_DIR}; usando SHA-256 de ${IDF_VER}")
    else()
        set(ESP_IDF_COMMIT_HASH "unknown")
    endif()
endif()

message(STATUS "ESP-IDF Commit Hash (GitHub): ${ESP_IDF_COMMIT_HASH}")

target_compile_definitions(${COMPONENT_LIB} PRIVATE
    ESP_IDF_COMMIT_HASH="${ESP_IDF_COMMIT_HASH}"
)
