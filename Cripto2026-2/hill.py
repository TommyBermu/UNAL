# código hecho por Tomas Bermudez

# Cifrado de Hill: cifra bloques de n letras (n = 2 o 3) multiplicando la matriz
# clave K por cada bloque, todo modulo m (m = tamaño del alfabeto dado).
#
# Cifrar:    C = K   · P mod m
# Descifrar: P = K^-1 · C mod m   (K^-1 = inverso modular de la matriz clave)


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


# algoritmo de Euclides para el máximo común divisor
def mcd(a, b):
    while b != 0:
        a, b = b, a % b
    return a


# inverso multiplicativo de "a" modulo m, es decir, el número d tal que
# a*d ≡ 1 (mod m). Se busca probando los valores de 0 a m-1
def inverso_modular(a, m):
    a = a % m
    for d in range(m):
        if (a * d) % m == 1:
            return d
    # si no existe (mcd(a, m) != 1) se devuelve None
    return None


# determinante de la matriz (solo para 2x2 y 3x3)
def determinante(matriz, n):
    if n == 2:
        return matriz[0][0] * matriz[1][1] - matriz[0][1] * matriz[1][0]
    # para 3x3 se usa la regla de Sarrus / expansión por la primera fila
    a, b, c = matriz[0]
    d, e, f = matriz[1]
    g, h, i = matriz[2]
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)


# matriz adjunta (traspuesta de la matriz de cofactores). Se calcula normal,
# sin módulo; las entradas pueden salir negativas y el módulo final las arregla
def adjunta(matriz, n):
    if n == 2:
        # para 2x2: se intercambia la diagonal principal y se cambia el signo de la otra
        return [
            [matriz[1][1], -matriz[0][1]],
            [-matriz[1][0], matriz[0][0]],
        ]

    # para 3x3 se calcula el cofactor de cada posición y luego se traspone
    cofactores = []
    for fila in range(3):
        fila_cof = []
        for columna in range(3):
            # menor: la matriz 2x2 que queda al quitar la fila y la columna actuales
            menor = []
            for r in range(3):
                for s in range(3):
                    if r != fila and s != columna:
                        menor.append(matriz[r][s])
            det_menor = menor[0] * menor[3] - menor[1] * menor[2]
            signo = (-1) ** (fila + columna)
            fila_cof.append(signo * det_menor)
        cofactores.append(fila_cof)

    # se traspone la matriz de cofactores para obtener la adjunta
    adj = [[cofactores[columna][fila] for columna in range(3)] for fila in range(3)]
    return adj


# matriz inversa modulo m, siguiendo los pasos del inverso modular:
# 1. determinante y se le aplica módulo
# 2. inverso modular del determinante (en vez de 1/det)
# 3. matriz adjunta (normal)
# 4. K^-1 = det_inv * adjunta y al final se aplica módulo a cada entrada
def inversa_modular(matriz, n, m):
    det = determinante(matriz, n) % m

    # si el determinante no es invertible modulo m, la clave no sirve
    det_inv = inverso_modular(det, m)
    if det_inv is None:
        return None

    adj = adjunta(matriz, n)

    inversa = []
    for fila in range(n):
        nueva = []
        for columna in range(n):
            nueva.append((det_inv * adj[fila][columna]) % m)
        inversa.append(nueva)
    return inversa


# multiplica la matriz n x n por un vector (bloque) de n elementos, modulo m
def multiplicar(matriz, vector, n, m):
    resultado = []
    for fila in range(n):
        suma = 0
        for columna in range(n):
            suma += matriz[fila][columna] * vector[columna]
        resultado.append(suma % m)
    return resultado


# se filtra el texto para dejar solo caracteres que estén en el alfabeto
def limpiar_texto(texto, alfabeto):
    resultado = ""
    for caracter in texto:
        if caracter in alfabeto:
            resultado += caracter
    return resultado


# procesa el texto bloque por bloque usando la matriz dada (K para cifrar, K^-1 para descifrar)
def procesar(texto, matriz, n, alfabeto):
    m = len(alfabeto)
    texto = limpiar_texto(texto, alfabeto)

    # diccionario para pasar de caracter a índice rápidamente
    indice = dict()
    for i in range(m):
        indice[alfabeto[i]] = i

    # si el texto no es múltiplo de n se rellena con el primer caracter del alfabeto
    while len(texto) % n != 0:
        texto += alfabeto[0]

    resultado = ""
    for inicio in range(0, len(texto), n):
        bloque = texto[inicio : inicio + n]
        # se pasa el bloque a vector de números
        vector = [indice[c] for c in bloque]
        # se multiplica la matriz por el vector
        nuevo = multiplicar(matriz, vector, n, m)
        # se vuelven a letras
        bloque_cifrado = "".join(alfabeto[v] for v in nuevo)
        print(f"{bloque} {vector} -> {nuevo} {bloque_cifrado}")
        resultado += bloque_cifrado
    return resultado


with open("entrada_hill.txt", "r", encoding="utf-8") as file:
    lineas = file.readlines()

# primera linea: alfabeto
alfabeto = extraer_elementos_por_salto(lineas[0])
m = len(alfabeto)

# segunda linea: n (tamaño de la matriz, 2 o 3)
n = int(lineas[1].strip())

# siguientes n lineas: filas de la matriz clave K (números separados por espacio)
K = []
for fila in range(n):
    numeros = lineas[2 + fila].split()
    K.append([int(x) for x in numeros])

# última linea (después de la matriz): el texto a cifrar o descifrar
texto = lineas[2 + n].strip()

# se valida que el alfabeto no tenga caracteres repetidos
if len(alfabeto) != len(set(alfabeto)):
    print("Error: el alfabeto tiene caracteres repetidos.")
    exit()

# se valida que la clave sea invertible: mcd(det(K), m) = 1
det = determinante(K, n) % m
if mcd(det, m) != 1:
    print(f"Error: det(K) mod {m} = {det} no es invertible (mcd con {m} != 1).")
    print("La matriz clave no sirve, no se podría descifrar.")
    exit()

print(f"Alfabeto de {m} caracteres, bloques de {n}.")
print(f"det(K) mod {m} = {det}")
print()

opcion = int(input("""
    1. Encriptar
    2. Desencriptar
"""))

if opcion == 1:
    print(f"\nTexto encriptado: {procesar(texto, K, n, alfabeto)}")
else:
    # para descifrar se usa la inversa modular de la clave
    K_inv = inversa_modular(K, n, m)
    print("Matriz inversa (K^-1 mod " + str(m) + "):")
    for fila in K_inv:
        print(fila)
    print()
    print(f"Texto desencriptado: {procesar(texto, K_inv, n, alfabeto)}")
