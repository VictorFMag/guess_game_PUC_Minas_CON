# Guess Game com Docker Compose

Infraestrutura em Docker Compose para o [jogo de adivinhação](https://github.com/fams/guess_game):
backend Flask (2 instâncias), banco Postgres com volume persistente e NGINX como proxy reverso
com balanceamento de carga, servindo também o frontend React.

> O código das aplicações **não foi alterado**. As instruções originais do jogo estão em [README-jogo.md](README-jogo.md).

## URL de acesso

Depois do `docker compose up`, acesse: **http://localhost**

(Se a porta 80 estiver ocupada, troque `HTTP_PORT` no `.env`, por exemplo `HTTP_PORT=8080` → http://localhost:8080)

## Arquitetura

```mermaid
flowchart TD
    U[Navegador] -->|http://localhost| N[frontend - NGINX]
    N -->|/api| B1[backend1 - Flask]
    N -->|/api| B2[backend2 - Flask]
    B1 --> DB[(db - Postgres)]
    B2 --> DB
    DB --- V[(volume pgdata)]
```

O navegador só fala com o NGINX. Ele entrega o React em `/` e repassa o que chega em `/api` para os dois backends, que gravam no Postgres.

## Estrutura dos arquivos adicionados

| Arquivo | Função |
|---|---|
| `docker-compose.yml` | Define e orquestra os serviços, volume e redes |
| `.env` | Versões das imagens, credenciais do banco e porta exposta |
| `Dockerfile.backend` | Imagem do backend Flask (Python 3.12) |
| `Dockerfile.frontend` | Build multi-stage: Node 18.17 compila o React, NGINX serve o resultado |
| `nginx/default.conf` | Proxy reverso + balanceamento de carga entre backends |
| `docker/healthcheck.py` | Healthcheck do backend: verifica o Flask e a conexão com o banco |
| `.dockerignore` | Evita enviar `node_modules`, `.venv` etc. para o build |

## Decisões de design

### Serviços
- **db** – imagem oficial `postgres`. Possui `healthcheck` (`pg_isready`); os backends só sobem quando o banco está pronto (`depends_on: condition: service_healthy`), porque o backend conecta no banco já na inicialização.
- **backend1 / backend2** – a mesma imagem do backend, definida uma única vez com uma âncora YAML (`x-backend`). Configurado via variáveis `FLASK_DB_*` (as mesmas do `start-backend.sh` original), com `FLASK_DB_HOST=db`.
- **frontend** – NGINX contendo o build do React. É o único serviço com porta publicada no host.

### Integração frontend ↔ backend
O React usa `REACT_APP_BACKEND_URL` para montar as URLs (`/create`, `/guess/<id>`). Na build ela recebe o valor relativo `/api`, então o navegador chama `http://localhost/api/create`, e o NGINX remove o prefixo `/api` e repassa para `backend:/create`. Tudo fica na mesma origem: sem CORS e sem expor os backends.

### Balanceamento de carga
- Bloco `upstream backend` com `backend1` e `backend2`, estratégia **round-robin** (padrão do NGINX), adequada porque o backend é stateless (o estado fica no Postgres).
- `max_fails=3 fail_timeout=10s`: uma instância com falha sai temporariamente do pool.
- `proxy_next_upstream error timeout http_502 http_503 http_504`: se não for possível conectar a uma instância, a requisição vai para a outra. Por padrão, o NGINX não repete um `POST` que já foi enviado ao backend (para não executá-lo duas vezes). Por isso, uma jogada em andamento no momento exato da queda pode falhar; as próximas seguem pela outra instância.
- `resolver` + `resolve`: o NGINX consulta o DNS interno do Docker e atualiza os IPs quando um backend é recriado, sem precisar ser reiniciado.

Optei por dois serviços nomeados em vez de `deploy.replicas`, porque com nomes fixos o pool fica explícito e cada instância pode ser reiniciada/inspecionada separadamente.

### Volumes
- Volume nomeado **`pgdata`** montado em `/var/lib/postgresql/data`. Os dados sobrevivem a `docker compose down`, à recriação do container e à troca de versão da imagem. Só são apagados com `docker compose down -v`.

### Redes
- **backend-net**: db, backend1, backend2 e frontend (NGINX precisa alcançar os backends).
- **frontend-net**: rede do NGINX, por onde a porta publicada é exposta.
- O Postgres e os backends **não publicam portas** no host; o único ponto de entrada é o NGINX.

### Resiliência
- Todos os serviços usam `restart: unless-stopped`: se um container falhar (ou o Docker reiniciar), ele é reiniciado automaticamente.
- Healthchecks no Postgres e no backend.
- **Queda do banco:** o jogo abre uma única conexão com o Postgres e não reconecta. Como o código não deve ser alterado, o healthcheck do backend (a cada 10s) também verifica essa conexão. Se ela caiu, ele encerra o Flask e o Docker reinicia o container, que se conecta de novo. Pode haver erros por alguns segundos até a recuperação.
- Com 2 backends + `proxy_next_upstream`, a queda de um backend não derruba o jogo.

## Instalação e execução

Pré-requisitos: Docker e Docker Compose v2.

```bash
git clone https://github.com/VictorFMag/guess_game_PUC_Minas_CON.git
cd guess_game_PUC_Minas_CON
docker compose up -d --build
```

Acesse **http://localhost**.

Comandos úteis:

```bash
docker compose ps                 # status (healthy) dos serviços
docker compose logs -f backend1   # logs de um serviço
docker compose down               # para tudo (mantém os dados)
docker compose down -v            # para tudo e APAGA o volume do banco
```

### Como jogar
1. Em http://localhost, clique em *Create a Game* (ou *Maker* no menu), digite a senha secreta e guarde o `game_id`.
2. Clique em *Join a Game* (ou *Breaker* no menu), informe o `game_id` e tente adivinhar.

### Testando a API pelo proxy

Comandos para `cmd` ou bash (troque `GAME_ID` pelo valor recebido):

```bash
curl -X POST http://localhost/api/create -H "Content-Type: application/json" -d "{\"password\":\"segredo\"}"
curl -X POST http://localhost/api/guess/GAME_ID -H "Content-Type: application/json" -d "{\"guess\":\"segredo\"}"
```

### Testando a resiliência

```bash
# Derruba um backend: o jogo continua funcionando pelo outro
docker compose stop backend1
# ... jogue normalmente ...
docker compose start backend1

# Simula uma falha (o processo do Flask morre): o Docker reinicia o container sozinho
docker compose exec backend2 python -c "import os,signal; os.kill(1, signal.SIGINT)"
docker compose ps
# o STATUS do backend2 mostra que ele acabou de subir

# Simula uma falha do banco: ele reinicia e os backends se reconectam
docker compose exec db sh -c "kill -INT 1"
# aguarde cerca de 30 segundos e jogue com o mesmo game_id

# (obs.: `docker compose stop/kill` é parada manual, e o Docker não reinicia nesse caso)
```

### Testando a persistência

```bash
docker compose down
docker compose up -d
# o game_id criado antes continua válido
```

## Evidências de funcionamento

Testes executados no `cmd`, na pasta do projeto, um comando por vez.

**1. Containers no ar:** os 4 serviços estão rodando, com banco e backends `healthy`.

![Passo 1](prints/01.png)

**2. Criação de jogo pelo proxy:** `POST /api/create` devolve o `game_id` (`MrvxpQfA`).

![Passo 2](prints/02.png)

**3. Chutes:** com a senha errada, o jogo informa quantas letras acertou; com a certa, responde `Correct`.

![Passo 3](prints/03.png)

**4. Balanceamento de carga:** os logs mostram requisições atendidas tanto pelo `backend1` quanto pelo `backend2`.

![Passo 4](prints/04.png)

**5. Falha de um backend:** com o `backend1` parado, o jogo continua respondendo `Correct`, atendido pelo `backend2`.

![Passo 5](prints/05.png)

**6. Recuperação:** o `backend1` é religado e volta a ficar `healthy`.

![Passo 6](prints/06.png)

**7. Derrubando tudo:** `docker compose down` remove containers e redes; o volume do banco é mantido.

![Passo 7](prints/07.png)

**8. Persistência:** depois de subir tudo de novo, o mesmo `game_id` criado antes continua válido (`Correct`), pois os dados ficaram no volume `pgdata`.

![Passo 8](prints/08.png)

## Atualização dos componentes

As versões abaixo identificam as imagens Docker de cada componente. O Python 3.12 e o Node 18 do projeto original são mantidos.

Cada componente tem sua versão no arquivo **`.env`**. Atualizar é só trocar a versão e recriar o serviço; o Compose recria apenas o que mudou.

```env
BACKEND_VERSION=1.0.0
FRONTEND_VERSION=1.0.0
POSTGRES_VERSION=16-alpine
```

### Backend
Após alterar o código, troque `BACKEND_VERSION` no `.env` e gere a nova imagem:
```bash
docker compose build backend1 backend2
```
Atualize uma instância de cada vez. O `--wait` só termina quando ela está `healthy`, e a outra continua atendendo:
```bash
docker compose up -d --no-deps --wait backend1
docker compose up -d --no-deps --wait backend2
```
O NGINX encontra os novos IPs sozinho. Uma requisição em andamento durante a troca ainda pode falhar.

Se a imagem for publicada em um registry, ajuste o nome em `image:` uma única vez. Depois, basta trocar a versão no `.env` e usar `docker compose pull` no lugar do `build`.

### Frontend (e configuração do NGINX)
```bash
# no .env: FRONTEND_VERSION=1.1.0
docker compose up -d --build frontend
```

### Banco de dados
**Atualização dentro da mesma versão principal (16.x):** troque `POSTGRES_VERSION` no `.env` por uma versão 16.x mais nova, mantendo o final `-alpine`, e rode:
```bash
docker compose pull db
docker compose up -d --wait db
```
Os dados continuam no volume `pgdata`. Os backends reconectam sozinhos em alguns segundos.

**Troca da versão principal (ex.: 16 para 17):** o formato dos arquivos muda, então é preciso exportar e importar os dados. Use `cmd` ou bash (se mudou o usuário ou o banco no `.env`, ajuste `-U` e `-d`).

1. Ainda na versão antiga, pare a aplicação e faça o backup:
```bash
docker compose stop frontend backend1 backend2
docker compose exec -T db pg_dump -U postgres -d postgres > backup.sql
```
2. Confira se o `backup.sql` foi gerado corretamente e guarde uma cópia. **O próximo comando apaga o volume do banco:**
```bash
docker compose down -v
```
3. Troque `POSTGRES_VERSION` no `.env`, suba só o banco, restaure os dados e depois suba o restante:
```bash
docker compose up -d --wait db
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d postgres < backup.sql
docker compose up -d
```

### Voltar versão (rollback)
Para o backend ou o frontend, volte o valor no `.env` para a tag anterior e rode `docker compose up -d --no-build`. A imagem anterior precisa existir localmente ou no registry. Para voltar a versão principal do Postgres, é preciso restaurar um backup compatível.
