---
title: Monitor de firmware para dispositivos IoT con ESP32
subtitle: Informe ejecutivo y documentación técnica
course: Introducción a la Criptografía · Universidad Nacional de Colombia
date: 2026
lang: es
---

# 1. Resumen ejecutivo

En la mayoría de instalaciones IoT nadie revisa qué versión de software corre en cada dispositivo, y muchos equipos se quedan años con fallas de seguridad ya corregidas por el fabricante. Este proyecto construye un sistema que permite saber, en tiempo real, si un ESP32 está ejecutando la última versión oficial del framework ESP-IDF y, cuando no es así, qué vulnerabilidades conocidas lo afectan.

La verificación se basa en funciones hash. Al compilar el firmware se obtiene el Commit Hash (SHA-1) del repositorio de ESP-IDF usado en la compilación y se incrusta en el binario. Cada 60 segundos el dispositivo envía ese valor a un servidor Flask, que lo compara contra el Commit Hash del último release publicado por Espressif en GitHub. Si coinciden el equipo se marca como ACTUALIZADO. Si no, se marca como DESACTUALIZADO y el servidor busca CVEs en GitHub Security Advisories y en la base NVD del NIST, o muestra los cambios publicados entre la versión del equipo y la más reciente.

En las pruebas, un agente compilado con ESP-IDF v6.1.1 coincidió exactamente con el hash oficial de GitHub, y uno compilado con v5.5.6 fue detectado como desactualizado. Para v5.5.6 no se encontraron CVEs abiertos y el panel listó los cambios de 4 releases. Para una versión anterior como v5.3.1 el sistema listó 20 CVEs.

El resultado principal del análisis es que verificar el software no alcanza por sí solo. El dispositivo se autodeclara, el canal es HTTP sin cifrar y el servidor no autentica a quien reporta, así que un atacante en la misma red puede leer, alterar o falsificar reportes con técnicas como ARP poisoning o MAC spoofing. El informe cierra con medidas concretas para cerrar esas brechas.

# 2. Objetivo y alcance

El objetivo es dar visibilidad sobre el estado del firmware de una flota de ESP32 y relacionar ese estado con vulnerabilidades públicas, usando hashes como mecanismo de comparación.

El alcance incluye el agente que corre en el ESP32 (dos variantes, para ESP-IDF 5.5.6 y 6.1.1), el servidor de gestión con su panel web, la integración con las APIs de GitHub y NVD, y los scripts para compilar, ejecutar y trasladar el proyecto a otro equipo. Quedan fuera la actualización remota del firmware (OTA), la autenticación de dispositivos y el cifrado del canal, que se tratan como trabajo futuro en la sección 9.

# 3. Arquitectura del sistema

La figura 1 muestra la vista de componentes y conectores. A la izquierda están los clientes (el ESP32 y el navegador), en el centro el servidor de gestión y a la derecha los servicios externos de los que el servidor obtiene la información de referencia.

![Figura 1. Vista de componentes y conectores del sistema](img/arquitectura.png)

## 3.1 Componentes

| Componente | Ubicación en el proyecto | Responsabilidad |
|---|---|---|
| Agente ESP32 | `iot-integrity-agent-5.5.6/main/main.c` y `iot-integrity-agent-6.1.1/main/main.c` | Conectarse al Wi-Fi, calcular el SHA-256 de la partición en ejecución y enviar el reporte cada 60 s |
| Build CMake | `main/CMakeLists.txt` de cada agente | Ejecutar `git rev-parse HEAD` sobre `IDF_PATH` e inyectar el resultado como la macro `ESP_IDF_COMMIT_HASH` |
| API HTTP | `iot-management/app.py` | Exponer el endpoint del dispositivo y las rutas que usa el panel |
| Evaluador | función `evaluate_report()` en `app.py` | Comparar hash y versión, decidir el estado y pedir CVEs o cambios |
| Servicio GitHub | `services/github_service.py` | Obtener el último release de `espressif/esp-idf`, su commit, sus tags y los cambios entre versiones |
| Servicio CVEs | `services/vuln_service.py` | Unir GitHub Security Advisories y NVD en un catálogo y filtrar por versión |
| Storage | `services/storage.py` | Persistir reportes, configuración y caché de las APIs en SQLite, con acceso protegido por lock |
| Difusor SSE | `_broadcast_event()` y `/api/stream` en `app.py` | Empujar eventos al navegador apenas llega un reporte |
| Panel web | `templates/index.html` y `static/js/app.js` | Mostrar estado por dispositivo, historial, CVEs y cambios |

## 3.2 Conectores

| Conector | Origen y destino | Protocolo y formato | Momento |
|---|---|---|---|
| Inyección del hash | Build CMake hacia agente | Definición del preprocesador en tiempo de compilación | Una vez por compilación |
| Reporte del dispositivo | Agente hacia API | HTTP POST con JSON a `/iot/report`, puerto 8080 | Cada 60 s |
| Consultas del panel | Navegador hacia API | HTTP GET, POST y DELETE con respuestas JSON | A demanda |
| Eventos en vivo | Difusor hacia navegador | Server Sent Events en `/api/stream` | Cada reporte, sincronización o cambio de modo |
| Consulta de releases | Servicio GitHub hacia GitHub | HTTPS REST (`releases`, `git/ref/tags`, `compare`) | Caché de 15 min |
| Consulta de vulnerabilidades | Servicio CVEs hacia GitHub y NVD | HTTPS REST (`security-advisories` y `cves/2.0`) | Caché de 1 h |
| Persistencia | Servicios hacia SQLite | Llamadas `sqlite3` en el mismo proceso | Cada reporte y cada refresco de caché |

El estilo general es cliente y servidor con un repositorio compartido (SQLite) y un canal de publicación hacia el navegador. Dentro del servidor los componentes se comunican por llamadas a procedimiento en Python.

# 4. Funcionamiento detallado

## 4.1 Agente ESP32

Durante la compilación, el `CMakeLists.txt` del componente `main` lee el commit de la copia local de ESP-IDF. Si esa carpeta no es un repositorio git usa como respaldo el SHA-256 de la cadena de versión, y si tampoco la encuentra deja el valor `unknown`. El hash queda fijo dentro del binario, de modo que no hace falta editarlo a mano en `secrets.h`.

Al arrancar, el programa inicializa NVS, se conecta como estación Wi-Fi con WPA2 (hasta 10 reintentos) y entra en un ciclo infinito. En cada vuelta obtiene la versión con `esp_get_idf_version()`, calcula el SHA-256 de la partición en ejecución con `esp_partition_get_sha256()` y envía el siguiente JSON:

```json
{
  "device_id": "ESP32-001",
  "firmware_version": "v6.1.1",
  "sha256": "051e4c4eb20346e043cdd47bc388fde75ff8af63",
  "firmware_sha256": "<SHA-256 de la partición, 64 caracteres hex>"
}
```

El campo `sha256` conserva ese nombre por compatibilidad con la primera versión del servidor, aunque hoy transporta el Commit Hash de ESP-IDF. El campo `firmware_sha256` viaja en el reporte pero el servidor todavía no lo usa.

Las dos variantes del agente tienen el mismo código. La de 5.5.6 usa el componente `json` incluido en ESP-IDF y la de 6.1.1 descarga `espressif/cjson` desde el gestor de componentes, porque esa versión ya no trae el componente integrado.

## 4.2 Servidor de gestión

Cuando llega un reporte, el servidor valida que existan `device_id`, `firmware_version` y `sha256`, y responde 400 si falta alguno. Luego el evaluador hace tres cosas en orden.

Primero normaliza el hash recibido y lo busca entre los valores conocidos del último release: el Commit Hash del tag (también acepta prefijos de 7 caracteres o más), el SHA-256 del paquete del release, el SHA-256 del commit, el SHA del tag y el SHA-256 de la etiqueta de versión. Si no coincide con el último, revisa los releases anteriores indexados para saber a cuál corresponde.

Después interpreta la versión como una tupla (mayor, menor, parche) y la compara con la del último release.

Por último decide el estado según el modo de comparación configurado:

| Modo | Regla para ACTUALIZADO |
|---|---|
| Hash estricto (`strict_hash`, por defecto) | El hash coincide con un valor oficial del último release |
| Versión y hash (`hybrid_version`) | El hash coincide, o la versión reportada es igual o mayor que la última |

Si el estado es DESACTUALIZADO, el servicio de CVEs filtra el catálogo usando los rangos de ramas de GitHub Advisories y las configuraciones CPE de NVD, y cuenta los resultados por severidad (crítica, alta, media y baja). Si la versión no tiene CVEs conocidos, el servicio de GitHub consulta el endpoint `compare` y las notas de cada release intermedio para mostrar mejoras, correcciones de seguridad y cambios incompatibles.

El reporte evaluado se guarda en SQLite, se imprime un resumen en consola, se publica un evento `new_report` por SSE y se responde al ESP32 con el veredicto.

Las consultas a GitHub y NVD se guardan en memoria y en SQLite. Si una API falla, el sistema sigue funcionando con la última copia guardada y la marca como desactualizada. Al iniciar, un hilo en segundo plano precarga ambas cachés. Las variables de entorno `GITHUB_TOKEN` y `NVD_API_KEY` son opcionales y sirven para subir los límites de consultas de cada API.

## 4.3 Panel web

El panel carga el estado inicial con `/api/state` y luego mantiene abierta una conexión SSE con `/api/stream`. El servidor envía un latido cada 20 segundos para que la conexión no se cierre. Con eso la tabla de dispositivos, el historial y el detalle de CVEs o cambios se actualizan sin recargar la página. El panel también permite forzar una sincronización con GitHub y NVD, cambiar el modo de comparación y borrar el historial.

# 5. Interfaz del servidor

| Método | Ruta | Uso |
|---|---|---|
| POST | `/iot/report` | Recibe el reporte del ESP32 y devuelve el veredicto |
| GET | `/` | Panel web |
| GET | `/api/state` | Estado completo: último release, dispositivos, historial, modo y URLs de conexión |
| GET | `/api/reports/<id>` | Detalle de un reporte con sus CVEs o cambios |
| DELETE | `/api/reports` | Borra el historial |
| POST | `/api/sync` | Fuerza la actualización de GitHub y del catálogo de CVEs |
| POST | `/api/settings/mode` | Cambia entre `strict_hash` y `hybrid_version` |
| GET | `/api/vulnerabilities?version=` | Consulta CVEs para una versión dada |
| GET | `/api/changelog?from=&to=` | Consulta los cambios entre dos versiones |
| GET | `/api/stream` | Canal SSE con los eventos `connected`, `new_report`, `sync_updated` y `mode_changed` |

# 6. Modelo de datos

La base `iot-management/data/iot_monitor.db` tiene dos tablas. La tabla `settings` guarda pares clave y valor con su fecha, y se usa tanto para el modo de comparación como para la caché en JSON de las APIs externas. La tabla `reports` guarda cada reporte con su fecha, el dispositivo, la versión reportada e interpretada, el hash recibido, los valores oficiales del último release, el tipo de coincidencia, el estado y su justificación, los conteos por severidad, y las listas de vulnerabilidades y cambios en formato JSON. Hay índices por dispositivo y por fecha para que el historial cargue rápido. Si la base es de una versión anterior, el servidor agrega la columna `changelog_json` al arrancar, sin perder datos.

# 7. Despliegue y operación

Para el servidor se necesita Python 3 con Flask 3, flask-cors, requests y packaging, que están en `requirements.txt`. Para el agente se necesita ESP-IDF 5.5.6 o 6.1.1 instalado desde su repositorio git, porque de ahí sale el Commit Hash.

La carpeta `scripts/` automatiza el trabajo en Windows y en Linux:

| Script | Función |
|---|---|
| `iniciar_servidor.sh` y `.bat` | Crean el entorno virtual, instalan dependencias y levantan el servidor en el puerto 8080 |
| `compilar_esp32.sh` y `.bat` | Detectan la instalación de ESP-IDF según la versión elegida, ofrecen actualizar `secrets.h`, ejecutan `idf.py fullclean build` y opcionalmente `flash monitor` |
| `actualizar_secrets.py` | Pide SSID, clave, IP del servidor e ID del dispositivo y reescribe `secrets.h` (propone la IP local detectada) |
| `abrir_puerto_8080_windows.bat` | Abre el puerto en el firewall de Windows |
| `empaquetar_para_otra_pc.py` | Genera `proyecto_portable.zip` sin `.venv`, `build`, `.git` ni cachés de Python |

En operación normal el servidor imprime al iniciar la URL que debe ir en `MANAGEMENT_URL`, y el ESP32 empieza a aparecer en el panel unos segundos después de conectarse al Wi-Fi.

# 8. Resultados de las pruebas

| Escenario | Hash del ESP32 | Resultado |
|---|---|---|
| Agente con ESP-IDF v6.1.1 | `051e4c4eb20346e043cdd47bc388fde75ff8af63`, igual al de GitHub | ACTUALIZADO |
| Agente con ESP-IDF v5.5.6 | Distinto al de v6.1.1 | DESACTUALIZADO, 0 CVEs y cambios de 4 releases con mejoras, parches de seguridad y cambios incompatibles |
| Versión anterior (v5.3.1) | Distinto al de v6.1.1 | DESACTUALIZADO con 20 CVEs listados |

En todos los casos el panel registró la fecha y hora de cada verificación y se actualizó en vivo por SSE.

# 9. Análisis de seguridad

## 9.1 Limitaciones encontradas

| Riesgo | Causa | Impacto |
|---|---|---|
| El dispositivo se autodeclara | El hash y la versión los reporta el propio ESP32 y nadie los verifica de forma independiente | Un equipo manipulado puede decir que está al día |
| Sin autenticación | El servidor acepta cualquier JSON con un `device_id` | Cualquiera en la red puede inventar dispositivos o reportes |
| Sin cifrado | El reporte viaja por HTTP plano | Lectura y modificación en tránsito |
| Repetición de reportes | El mensaje no lleva marca de tiempo, nonce ni firma | Se puede reenviar un reporte válido antiguo |
| ARP poisoning | Falta de protección en la capa 2 de la red local | Un atacante se pone en medio y altera los reportes |
| MAC spoofing | La MAC se puede clonar sin esfuerzo | Suplantación de un equipo legítimo |
| Credenciales en texto plano | `secrets.h` guarda SSID y clave del Wi-Fi dentro del código | Quien tenga el código o lea la flash obtiene la clave de la red |
| Panel sin control de acceso | Las rutas para borrar historial, cambiar el modo o sincronizar no piden credenciales y CORS está abierto | Cualquier equipo de la red puede alterar la configuración |
| Búsqueda en NVD por palabra clave | La consulta usa `keywordSearch=ESP-IDF` con 100 resultados por página | Puede haber falsos positivos o CVEs que no aparezcan |

La conclusión es que el punto débil no es la función hash sino el entorno. SHA-1 y SHA-256 cumplen bien su papel de identificar una versión, pero un hash sin firma y sin un canal confiable solo prueba que alguien conoce ese valor, no que el dispositivo realmente lo esté ejecutando.

## 9.2 Recomendaciones

Para el canal, lo primero es pasar a HTTPS. El cliente HTTP de ESP-IDF soporta TLS y puede validar el certificado del servidor incluido en el firmware. Con TLS mutuo (un certificado por dispositivo) el servidor además sabría quién reporta.

Para el contenido del reporte, conviene firmar cada mensaje con HMAC-SHA256 usando una clave por dispositivo, e incluir una marca de tiempo y un contador para rechazar repeticiones. La clave debería guardarse en NVS cifrada o en eFuse y no en el código fuente.

Para el dispositivo, Secure Boot v2 y Flash Encryption impiden instalar firmware no firmado y leer secretos desde la memoria flash. Con eso el hash reportado vuelve a tener valor, porque un firmware modificado no arrancaría. Un paso más sería usar el valor `firmware_sha256`, que hoy se ignora, contra una lista de binarios aprobados.

Para la red, las medidas más simples y efectivas son WPA2 o WPA3 con una clave larga y WPS desactivado, aislamiento de clientes, una red o VLAN separada para IoT, IP fija y entrada ARP estática para el servidor, y el firmware del router al día. El filtro por MAC ayuda poco porque la MAC se falsifica fácil, así que solo vale como capa adicional.

Para el servidor, hay que proteger el panel y las rutas administrativas con autenticación, limitar CORS al origen del propio panel y mantener el servidor solo dentro de la red de gestión.

# 10. Conclusiones

El sistema cumple su objetivo. Detecta al instante si un ESP32 usa la última versión de ESP-IDF comparando hashes reales contra GitHub, y cuando no la usa muestra las vulnerabilidades que lo afectan o los cambios que se está perdiendo, todo con fecha, hora e historial.

También deja claro el límite de este enfoque. Comparar hashes es útil para tener visibilidad, pero la confianza en el resultado depende de que el reporte no se pueda falsificar ni alterar en el camino. Con HTTP y sin autenticación, un atacante en la red local tiene margen para engañar al servidor. La seguridad real se logra sumando capas: canal cifrado, identidad criptográfica del dispositivo, arranque seguro, una red bien configurada y control del acceso físico a los equipos.

# Anexo A. Estructura del proyecto

```text
ProyectoIoT/
├── iot-integrity-agent-5.5.6/    Agente para ESP-IDF 5.5.6 (componente json nativo)
│   └── main/                     main.c, CMakeLists.txt, secrets.h
├── iot-integrity-agent-6.1.1/    Agente para ESP-IDF 6.1.1 (espressif/cjson)
│   └── main/                     main.c, CMakeLists.txt, idf_component.yml, secrets.h
├── iot-management/               Servidor Flask y panel web
│   ├── app.py                    Rutas, evaluador y difusor SSE
│   ├── services/                 github_service.py, vuln_service.py, storage.py
│   ├── templates/ y static/      Panel web (HTML, CSS y JavaScript)
│   └── data/                     Base SQLite iot_monitor.db
├── scripts/                      Arranque, compilación, configuración y empaquetado
├── presentacion/                 Fuente HTML de la presentación
└── informe/                      Este informe y sus imágenes
```
