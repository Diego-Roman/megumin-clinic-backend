import urllib.request
import json
import time

nombre_instancia = "clinica_paciencia_1"
url_create = "http://localhost:8080/instance/create"
url_connect = f"http://localhost:8080/instance/connect/{nombre_instancia}"

headers = {
    "apikey": "megumin_secret_key",
    "Content-Type": "application/json"
}

payload = {
    "instanceName": nombre_instancia,
    "qrcode": True,
    "integration": "WHATSAPP-BAILEYS"
}

print(f"1. Solicitando creación limpia de '{nombre_instancia}'...")
try:
    req = urllib.request.Request(url_create, data=json.dumps(payload).encode('utf-8'), headers=headers, method='POST')
    urllib.request.urlopen(req)
    print("Instancia creada. Dándole a Baileys el tiempo que necesita para arrancar...")
except Exception as e:
    print(f"Nota en creación: {e}")

# Ciclo de paciencia adaptado al hardware
for i in range(1, 8):
    time.sleep(10) # 10 segundos de respiro profundo
    print(f"\n2. Buscando QR generado... (Intento {i}/7)")
    
    try:
        req_get = urllib.request.Request(url_connect, headers={"apikey": "megumin_secret_key"}, method='GET')
        with urllib.request.urlopen(req_get) as res_get:
            data_get = json.loads(res_get.read().decode())
            
            if "base64" in data_get:
                print("\n¡BINGO! AQUÍ ESTÁ EL QR. Copia todo este texto gigante:\n")
                print(data_get["base64"])
                break
            else:
                print("El motor sigue trabajando. Respuesta actual:", data_get)
                
    except Exception as e:
        print(f"Error al conectar: {e}")