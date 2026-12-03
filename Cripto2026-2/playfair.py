# código hecho por Tomas Bermudez


# se construye la matriz 5x5 a partir de la palabra clave
def construir_matriz(clave):
    alfabeto = "ABCDEFGHIKLMNOPQRSTUVWXYZ"  # 25 letras, la J se omite (se trata como I)

    # se recorre primero la clave y luego el alfabeto, agregando cada letra una sola vez
    vistos = []
    for caracter in clave + alfabeto:
        caracter = caracter.upper()
        # la J se trata como I
        if caracter == "J":
            caracter = "I"
        # solo se agregan letras del alfabeto que no se hayan agregado antes
        if caracter in alfabeto and caracter not in vistos:
            vistos.append(caracter)

    # se arma la matriz de 5x5 con las 25 letras
    matriz = []
    for fila in range(5):
        matriz.append(vistos[fila * 5 : fila * 5 + 5])
    return matriz


# se busca la posición (fila, columna) de una letra en la matriz
def buscar_posicion(matriz, letra):
    for fila in range(5):
        for columna in range(5):
            if matriz[fila][columna] == letra:
                return fila, columna


# se limpia el texto: solo letras, en mayúscula y con la J convertida en I
def limpiar_texto(texto):
    resultado = ""
    for caracter in texto.upper():
        if caracter.isalpha():
            if caracter == "J":
                caracter = "I"
            resultado += caracter
    return resultado


# se arma la lista de digramas (parejas de dos letras) aplicando las reglas de relleno
def armar_digramas(texto):
    digramas = []
    i = 0
    while i < len(texto):
        a = texto[i]
        # si es la última letra o la siguiente es igual, se rellena con X (o Q si la letra es X)
        if i + 1 >= len(texto) or texto[i + 1] == a:
            relleno = "X" if a != "X" else "Q"
            digramas.append(a + relleno)
            i += 1
        else:
            digramas.append(a + texto[i + 1])
            i += 2
    return digramas


# se procesa cada digrama según las reglas de Playfair (desplazamiento = +1 cifrar, -1 descifrar)
def procesar(texto, clave, desplazamiento):
    matriz = construir_matriz(clave)
    texto = limpiar_texto(texto)
    digramas = armar_digramas(texto)

    resultado = ""
    for par in digramas:
        f1, c1 = buscar_posicion(matriz, par[0])
        f2, c2 = buscar_posicion(matriz, par[1])

        if f1 == f2:
            # misma fila: se toma la letra a la derecha (o izquierda al descifrar)
            n1 = matriz[f1][(c1 + desplazamiento) % 5]
            n2 = matriz[f2][(c2 + desplazamiento) % 5]
            regla = "misma fila"
        elif c1 == c2:
            # misma columna: se toma la letra de abajo (o arriba al descifrar)
            n1 = matriz[(f1 + desplazamiento) % 5][c1]
            n2 = matriz[(f2 + desplazamiento) % 5][c2]
            regla = "misma columna"
        else:
            # rectángulo: cada letra toma la columna de la otra en su misma fila
            n1 = matriz[f1][c2]
            n2 = matriz[f2][c1]
            regla = "rectangulo"

        print(f"{par} -> {n1}{n2}  ({regla})")
        resultado += n1 + n2
    return resultado


with open("entrada_playfair.txt", "r", encoding="utf-8") as file:
    lineas = file.readlines()

# primera linea: palabra clave
clave = lineas[0].strip()

# segunda linea: el texto a cifrar o descifrar
texto = lineas[1].strip()

# se muestra la matriz usada
print("Matriz 5x5 (clave: " + clave + "):")
for fila in construir_matriz(clave):
    print(" ".join(fila))
print()

opcion = int(input("""
    1. Encriptar
    2. Desencriptar
"""))

if opcion == 1:
    print(f"\nTexto encriptado: {procesar(texto, clave, 1)}")
else:
    print(f"\nTexto desencriptado: {procesar(texto, clave, -1)}")
