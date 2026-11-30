# Healthcheck do container do backend (não faz parte do código do jogo).
#
# O jogo abre uma única conexão com o Postgres ao iniciar e não reconecta.
# Se essa conexão cair, encerramos o Flask e a política de restart do Docker
# sobe o container de novo, com uma conexão nova.
import os
import signal
import sys
import urllib.request

urllib.request.urlopen("http://localhost:5000/health", timeout=2)

# Em /proc/net/tcp, a porta 5432 aparece em hexadecimal (1538)
# e o estado 01 significa conexão estabelecida.
with open("/proc/net/tcp") as arquivo:
    conexoes = [linha.split() for linha in arquivo.readlines()[1:]]

if not any(c[2].endswith(":1538") and c[3] == "01" for c in conexoes):
    os.kill(1, signal.SIGINT)
    sys.exit(1)
