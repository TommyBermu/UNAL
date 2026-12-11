# código hecho por Tomas Bermudez

# Cifrado Playfair modificado: se recibe un alfabeto cualquiera (como en cesar_mod)
# y se arma una matriz NxN, donde N*N es la cantidad de caracteres del alfabeto
# (la cantidad de caracteres debe ser un cuadrado perfecto)
#
# igual que en el Playfair clásico, la J se combina con la I: el alfabeto del
# archivo trae la I pero no la J (ya viene fusionado), y el programa convierte
# cada J de la clave y del texto en I

import math


# se combina la J con la I (si el alfabeto dado tiene J, se trata como I)
def combinar_ij(caracter):
    if caracter == "J":
        return "I"
    return caracter


# esta función sirve para detectar si hay separador o no, si sí hay, entonces es
# el caracter que se repite en el alfabeto (el resto no se repiten) por lo que
# se supone que el cada dos carácteres es un caracter perteneciente al alfabeto
# los que están en medio son los separadores y se omiten
def extraer_elementos_por_salto(linea):
    linea = linea.strip()

    # Si la línea no tiene caracteres repetidos, no hay separador
    if len(linea) == len(set(linea)):
        return list(linea)

    # Slicing directo de paso 2 (toma índice 0, 2, 4, 6...)
    elementos = list(linea[::2])

    return elementos


# se construye la matriz NxN a partir de la palabra clave y el alfabeto dado
def construir_matriz(clave, alfabeto):
    n = int(math.isqrt(len(alfabeto)))

    # se recorre primero la clave y luego el alfabeto, agregando cada caracter una sola vez
    vistos = []
    for caracter in list(clave) + alfabeto:
        # la J se combina con la I antes de meterla a la matriz
        caracter = combinar_ij(caracter)
        # solo se agregan caracteres que pertenezcan al alfabeto y que no estén ya puestos
        if caracter in alfabeto and caracter not in vistos:
            vistos.append(caracter)

    # se arma la matriz de n x n
    matriz = []
    for fila in range(n):
        matriz.append(vistos[fila * n : fila * n + n])
    return matriz, n


# se busca la posición (fila, columna) de un caracter en la matriz
def buscar_posicion(matriz, n, caracter):
    for fila in range(n):
        for columna in range(n):
            if matriz[fila][columna] == caracter:
                return fila, columna


# se arma la lista de digramas (parejas) aplicando las reglas de relleno.
# relleno1 y relleno2 son los caracteres de relleno (el primero del alfabeto y,
# por si acaso coincide con la letra repetida, un segundo distinto)
def armar_digramas(texto, relleno1, relleno2):
    digramas = []
    i = 0
    while i < len(texto):
        a = texto[i]
        # si es el último caracter o el siguiente es igual, se rellena
        if i + 1 >= len(texto) or texto[i + 1] == a:
            relleno = relleno1 if a != relleno1 else relleno2
            digramas.append([a, relleno])
            i += 1
        else:
            digramas.append([a, texto[i + 1]])
            i += 2
    return digramas


# se filtra el texto para dejar solo caracteres que estén en el alfabeto
# (la J se convierte en I antes de filtrar, igual que en el Playfair clásico)
def limpiar_texto(texto, alfabeto):
    resultado = ""
    for caracter in texto:
        caracter = combinar_ij(caracter)
        if caracter in alfabeto:
            resultado += caracter
    return resultado


# se procesa cada digrama según las reglas de Playfair (desplazamiento = +1 cifrar, -1 descifrar)
def procesar(texto, clave, alfabeto, desplazamiento):
    matriz, n = construir_matriz(clave, alfabeto)
    texto = limpiar_texto(texto, alfabeto)

    # caracteres de relleno: los dos primeros del alfabeto
    relleno1 = alfabeto[0]
    relleno2 = alfabeto[1]
    digramas = armar_digramas(texto, relleno1, relleno2)

    resultado = ""
    for par in digramas:
        f1, c1 = buscar_posicion(matriz, n, par[0])
        f2, c2 = buscar_posicion(matriz, n, par[1])

        if f1 == f2:
            # misma fila: se toma el caracter a la derecha (o izquierda al descifrar)
            x1 = matriz[f1][(c1 + desplazamiento) % n]
            x2 = matriz[f2][(c2 + desplazamiento) % n]
            regla = "misma fila"
        elif c1 == c2:
            # misma columna: se toma el caracter de abajo (o arriba al descifrar)
            x1 = matriz[(f1 + desplazamiento) % n][c1]
            x2 = matriz[(f2 + desplazamiento) % n][c2]
            regla = "misma columna"
        else:
            # rectángulo: cada caracter toma la columna del otro en su misma fila
            x1 = matriz[f1][c2]
            x2 = matriz[f2][c1]
            regla = "rectangulo"

        print(f"{par[0]}{par[1]} -> {x1}{x2}  ({regla})")
        resultado += x1 + x2
    return resultado


with open("entrada_playfair_mod.txt", "r", encoding="utf-8") as file:
    lineas = file.readlines()

# primera linea: alfabeto
alfabeto = extraer_elementos_por_salto(lineas[0])

# segunda linea: palabra clave
clave = lineas[1].strip()

# tercera linea: el texto a cifrar o descifrar
texto = lineas[2].strip()

# se valida que el alfabeto no tenga caracteres repetidos
if len(alfabeto) != len(set(alfabeto)):
    print("Error: el alfabeto tiene caracteres repetidos.")
    exit()

# se valida que la cantidad de caracteres sea un cuadrado perfecto
n = math.isqrt(len(alfabeto))
if n * n != len(alfabeto):
    print(
        f"Error: el alfabeto tiene {len(alfabeto)} caracteres y no es un cuadrado perfecto."
    )
    exit()

# se muestra la matriz usada
print(f"Matriz {n}x{n} (clave: {clave}):")
matriz, _ = construir_matriz(clave, alfabeto)
for fila in matriz:
    print(" ".join(fila))
print()

opcion = int(input("""
    1. Encriptar
    2. Desencriptar
"""))

if opcion == 1:
    print(f"\nTexto encriptado: {procesar(texto, clave, alfabeto, 1)}")
else:
    print(f"\nTexto desencriptado: {procesar(texto, clave, alfabeto, -1)}")
