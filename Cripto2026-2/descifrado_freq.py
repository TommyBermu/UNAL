# código hecho por Tomas Bermudez
# Criptoanálisis de un cifrado monoalfabético por análisis de frecuencias,
# siguiendo el método del libro de Stallings (frecuencias de letras + digramas):
#
# 1. se cuentan las frecuencias de las letras del texto cifrado y se comparan con
#    las del idioma (inglés / castellano) para proponer una hipótesis inicial
# 2. se cuentan los digramas del texto cifrado y se comparan con los más comunes
#    del idioma (th / de ...) para desempatar y afinar
# 3. se muestra el "esqueleto" del texto descifrado con el mapeo propuesto
# 4. el usuario ajusta correspondencias a mano (prueba y error) hasta leer el mensaje


# frecuencias relativas de las letras (en %) del inglés. Fuente: Stallings Fig 3.5
FREC_INGLES = {
    "E": 12.70,
    "T": 9.06,
    "A": 8.17,
    "O": 7.51,
    "I": 6.97,
    "N": 6.75,
    "S": 6.33,
    "H": 6.09,
    "R": 5.99,
    "D": 4.25,
    "L": 4.03,
    "C": 2.78,
    "U": 2.76,
    "M": 2.41,
    "W": 2.36,
    "F": 2.23,
    "G": 2.02,
    "Y": 1.97,
    "P": 1.93,
    "B": 1.49,
    "V": 0.98,
    "K": 0.77,
    "J": 0.15,
    "X": 0.15,
    "Q": 0.10,
    "Z": 0.07,
}

# frecuencias relativas de las letras (en %) del castellano
FREC_ESPANOL = {
    "E": 13.68,
    "A": 12.53,
    "O": 8.68,
    "S": 7.98,
    "R": 6.87,
    "N": 6.71,
    "I": 6.25,
    "D": 5.86,
    "L": 4.97,
    "C": 4.68,
    "T": 4.63,
    "U": 3.93,
    "M": 3.15,
    "P": 2.51,
    "B": 1.42,
    "G": 1.01,
    "V": 0.90,
    "Y": 0.90,
    "Q": 0.88,
    "H": 0.70,
    "F": 0.69,
    "Z": 0.52,
    "J": 0.44,
    "X": 0.22,
    "W": 0.02,
    "K": 0.01,
    "Ñ": 0.31,
}

# digramas más comunes de cada idioma, en orden de frecuencia (el primero es el más común)
DIGRAMAS_INGLES = ["TH", "HE", "IN", "ER", "AN", "RE", "ON", "AT", "EN", "ND"]
DIGRAMAS_ESPANOL = ["DE", "ES", "EN", "EL", "LA", "OS", "AR", "UE", "RA", "ER"]


# se filtra el texto para dejar solo letras y pasarlas a mayúscula
def limpiar_texto(texto):
    resultado = ""
    for caracter in texto.upper():
        if caracter.isalpha():
            resultado += caracter
    return resultado


# cuenta cuántas veces aparece cada letra y lo devuelve en %
def frecuencia_letras(texto):
    conteo = dict()
    for caracter in texto:
        conteo[caracter] = conteo.get(caracter, 0) + 1

    total = len(texto)
    frecuencias = dict()
    for letra in conteo:
        frecuencias[letra] = conteo[letra] * 100 / total
    return frecuencias


# cuenta cuántas veces aparece cada digrama (pareja de letras consecutivas)
def frecuencia_digramas(texto):
    conteo = dict()
    for i in range(len(texto) - 1):
        par = texto[i : i + 2]
        conteo[par] = conteo.get(par, 0) + 1
    return conteo


# se arma una hipótesis inicial: se ordenan las letras del cifrado por frecuencia
# y se emparejan con las letras del idioma ordenadas por frecuencia
def mapeo_inicial(frec_cifrado, frec_idioma):
    # letras del cifrado de mayor a menor frecuencia
    letras_cifrado = sorted(frec_cifrado, key=lambda l: frec_cifrado[l], reverse=True)
    # letras del idioma de mayor a menor frecuencia
    letras_idioma = sorted(frec_idioma, key=lambda l: frec_idioma[l], reverse=True)

    mapeo = dict()
    for i in range(len(letras_cifrado)):
        if i < len(letras_idioma):
            # letra cifrada (mayúscula) -> letra clara propuesta (minúscula)
            mapeo[letras_cifrado[i]] = letras_idioma[i].lower()
    return mapeo


# se afina la hipótesis con el digrama más frecuente: se asume que el digrama
# más común del cifrado corresponde al más común del idioma (th / de)
def afinar_con_digramas(mapeo, digramas_cifrado, digramas_idioma):
    if not digramas_cifrado:
        return mapeo

    # digrama más frecuente del texto cifrado
    mas_comun = max(digramas_cifrado, key=lambda d: digramas_cifrado[d])
    objetivo = digramas_idioma[0]  # el más común del idioma (TH o DE)

    # se asigna cada letra del digrama cifrado a la letra correspondiente del objetivo
    mapeo[mas_comun[0]] = objetivo[0].lower()
    mapeo[mas_comun[1]] = objetivo[1].lower()
    print(
        f"Digrama más común del cifrado: {mas_comun} -> se propone '{objetivo.lower()}'"
    )
    return mapeo


# muestra el "esqueleto": el texto cifrado traducido con el mapeo actual.
# las letras aún no resueltas se muestran como '_'
def mostrar_esqueleto(texto, mapeo):
    linea_cifrado = ""
    linea_claro = ""
    for caracter in texto:
        linea_cifrado += caracter
        linea_claro += mapeo.get(caracter, "_")
    print("Cifrado: " + linea_cifrado)
    print("Claro:   " + linea_claro)


# imprime una tabla de frecuencias ordenada de mayor a menor
def imprimir_frecuencias(titulo, frecuencias):
    print(titulo)
    ordenadas = sorted(frecuencias, key=lambda l: frecuencias[l], reverse=True)
    linea = ""
    for letra in ordenadas:
        linea += f"{letra}:{frecuencias[letra]:.2f}  "
    print(linea)
    print()


with open("entrada_descifrado.txt", "r", encoding="utf-8") as file:
    lineas = file.readlines()

# primera linea: idioma (ingles / espanol)
idioma = lineas[0].strip().lower()

# segunda linea en adelante: el texto cifrado (puede venir en varias lineas)
texto = limpiar_texto("".join(lineas[1:]))

# se eligen las tablas del idioma indicado
if idioma.startswith("ing"):
    frec_idioma = FREC_INGLES
    digramas_idioma = DIGRAMAS_INGLES
else:
    frec_idioma = FREC_ESPANOL
    digramas_idioma = DIGRAMAS_ESPANOL

# paso 1: frecuencias de letras del cifrado vs idioma
frec_cifrado = frecuencia_letras(texto)
imprimir_frecuencias("Frecuencias de letras del texto CIFRADO:", frec_cifrado)
imprimir_frecuencias(f"Frecuencias de letras del idioma ({idioma}):", frec_idioma)

# paso 2: digramas del cifrado
digramas_cifrado = frecuencia_digramas(texto)
print("Digramas más frecuentes del CIFRADO:")
ordenados = sorted(digramas_cifrado, key=lambda d: digramas_cifrado[d], reverse=True)
for par in ordenados[:10]:
    print(f"  {par}: {digramas_cifrado[par]}")
print(f"Digramas más comunes del idioma: {', '.join(digramas_idioma[:10])}")
print()

# hipótesis inicial (frecuencias de letras) afinada con el digrama más común
mapeo = mapeo_inicial(frec_cifrado, frec_idioma)
mapeo = afinar_con_digramas(mapeo, digramas_cifrado, digramas_idioma)
print()

# paso 3 y 4: se muestra el esqueleto y el usuario ajusta a mano (prueba y error)
print("=== Esqueleto con la hipótesis inicial ===")
mostrar_esqueleto(texto, mapeo)
print()

print("Ahora ajusta las correspondencias a mano (prueba y error).")
print("Escribe por ejemplo 'Z t' para fijar que la cifrada Z es la clara t.")
print("Escribe 'borrar Z' para quitar una correspondencia, o 'fin' para terminar.")

while True:
    entrada = input("> ").strip()
    if entrada.lower() == "fin":
        break
    partes = entrada.split()

    # quitar una correspondencia
    if len(partes) == 2 and partes[0].lower() == "borrar":
        cifrada = partes[1].upper()
        if cifrada in mapeo:
            del mapeo[cifrada]
        mostrar_esqueleto(texto, mapeo)
        continue

    # fijar una correspondencia: letra cifrada (mayúscula) -> letra clara (minúscula)
    if len(partes) == 2:
        cifrada = partes[0].upper()
        clara = partes[1].lower()
        # una sustitución es biyectiva: si otra letra cifrada ya apuntaba a esta
        # misma letra clara, se libera para no tener dos cifradas con la misma clara
        for otra in list(mapeo):
            if otra != cifrada and mapeo[otra] == clara:
                del mapeo[otra]
        mapeo[cifrada] = clara
        mostrar_esqueleto(texto, mapeo)
        continue

    print("No entendí. Usa 'Z t', 'borrar Z' o 'fin'.")

print()
print("=== Resultado final ===")
mostrar_esqueleto(texto, mapeo)
