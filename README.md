# Monitor NOC em Python

Mini ferramenta de **monitoramento de hosts e serviços** escrita em Python puro
(somente biblioteca padrão), inspirada na rotina de um **NOC (Network Operations
Center)**: verificar continuamente se servidores, links e serviços estão no ar,
registrar o histórico e alertar quando algo cai.

## O que ele faz

- Lê os alvos de um arquivo de configuração **JSON**
- Para cada alvo, faz uma das verificações:
  - **ping** (ICMP) — com *fallback* para conexão TCP (443/80) quando o ping não
    é viável no ambiente (sem permissão ou sem o utilitário `ping`)
  - **porta TCP** — tenta abrir conexão na porta indicada (ex.: 443, 3389, 22)
  - **HTTP/HTTPS** — faz uma requisição e registra o código de status
- Mostra no console uma tabela com **status (UP/DOWN)**, **tempo de resposta**
  e detalhe de cada verificação
- Exibe **⚠ ALERTA** para cada alvo que estiver DOWN
- Registra todos os resultados, com **timestamp**, em um **log CSV**
  (`logs/monitoramento.csv`), permitindo acompanhar o histórico de quedas
- Pode rodar em **ciclos repetidos** (`--ciclos` / `--intervalo`), como um
  monitoramento contínuo simples

## Requisitos

- Python 3.8 ou superior
- Nenhuma biblioteca externa (só a biblioteca padrão)

## Como rodar

```bash
# 1) Ajuste os alvos (ou use os de exemplo, que já vêm prontos)
cp alvos.exemplo.json alvos.json   # opcional: já existe um alvos.json de exemplo

# 2) Execute uma verificação única
python3 monitor.py

# 3) Ou monitore em ciclos, a cada 30 segundos
python3 monitor.py --ciclos 5 --intervalo 30

# Opções
python3 monitor.py --config outro_arquivo.json --saida logs/meu_log.csv
```

## Configuração (`alvos.json`)

```json
{
  "timeout_segundos": 3,
  "alvos": [
    { "nome": "DNS Google (8.8.8.8)", "tipo": "ping", "endereco": "8.8.8.8" },
    { "nome": "Google HTTPS (porta)", "tipo": "tcp",  "endereco": "google.com", "porta": 443 },
    { "nome": "Site Google",          "tipo": "http", "url": "https://www.google.com" }
  ]
}
```

| Tipo   | Campos obrigatórios     | O que verifica                                  |
|--------|-------------------------|-------------------------------------------------|
| `ping` | `endereco`              | Resposta ICMP (ou TCP 443/80 como fallback)     |
| `tcp`  | `endereco`, `porta`     | Se a porta TCP aceita conexão                   |
| `http` | `url`                   | Código de status HTTP/HTTPS (< 400 = UP)        |

## Exemplo de saída

```
Monitor NOC — 5 alvo(s), 1 ciclo(s), log em logs/monitoramento.csv

ALVO                         TIPO   STATUS       TEMPO  DETALHE
-----------------------------------------------------------------------------------------------
DNS Google (8.8.8.8)         ping   UP          12.0 ms  Resposta ICMP recebida
Google (host)                ping   UP          10.4 ms  Resposta ICMP recebida
Google HTTPS (porta)         tcp    UP           9.8 ms  Porta aberta
Site Google                  http   UP         105.3 ms  HTTP 200
DNS Cloudflare (1.1.1.1)     ping   UP           9.1 ms  Resposta ICMP recebida
-----------------------------------------------------------------------------------------------
Resumo: 5/5 alvos UP | 0 DOWN

Resultados registrados em: logs/monitoramento.csv
```

E quando algo cai, o alerta aparece no resumo:

```
Resumo: 4/5 alvos UP | 1 DOWN
  ⚠ ALERTA: Servidor interno (192.168.0.10:3389) está DOWN — Porta inacessível (ConnectionRefusedError)
```

O log CSV gerado tem as colunas:
`timestamp, nome, tipo, alvo, status, tempo_ms, detalhe`

## Relação com NOC e Zabbix

Em um NOC real, ferramentas como o **Zabbix** fazem exatamente este ciclo —
coleta periódica de disponibilidade e desempenho, registro histórico e disparo
de alertas (triggers) — em escala muito maior, com agentes, SNMP, gráficos e
notificações automáticas. Este projeto reproduz o **conceito central** de forma
didática e sem dependências: *verificar → medir → registrar → alertar*. É um
bom ponto de partida para entender, na prática, o que uma plataforma de
monitoramento faz por baixo dos panos.

## Estrutura do projeto

```
monitor-noc-python/
├── monitor.py           # Código principal
├── alvos.json           # Alvos usados na execução (exemplo incluso)
├── alvos.exemplo.json   # Modelo de configuração comentado
├── logs/                # Log CSV gerado (ignorado pelo git)
└── README.md
```

## Melhorias futuras

- [ ] Enviar alertas por e-mail ou Telegram quando um alvo cair
- [ ] Modo daemon com arquivo de log rotativo por dia
- [ ] Gráfico simples de disponibilidade (% de UP por alvo) a partir do CSV
- [ ] Verificação de certificado SSL (dias para expirar)
- [ ] Integração de leitura com a API do Zabbix
- [ ] Testes automatizados das funções de verificação

## Autor

Rafaell Korpalski — estudante de Engenharia da Computação e estagiário de
Suporte Técnico N1, com foco em Infraestrutura e NOC.
