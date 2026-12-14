#!/usr/bin/env python3
"""
Monitor NOC em Python — mini ferramenta de monitoramento de hosts e serviços.

Lê uma lista de alvos de um arquivo JSON, verifica cada um (ping, porta TCP
ou requisição HTTP), mostra um resumo no console com status UP/DOWN e tempo
de resposta, registra tudo em um log CSV com timestamp e sinaliza alertas
quando algum alvo está fora do ar.

Usa somente a biblioteca padrão do Python 3.

Uso:
    python3 monitor.py                      # usa alvos.json, 1 ciclo
    python3 monitor.py --ciclos 5 --intervalo 30
    python3 monitor.py --config outro.json --saida logs/meu_log.csv
"""

import argparse
import csv
import json
import os
import platform
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

# ---------------------------------------------------------------------------
# Verificações (cada uma devolve um dicionário de resultado)
# ---------------------------------------------------------------------------


def _resultado(nome, tipo, alvo, status, tempo_ms, detalhe):
    """Monta o dicionário padrão de resultado de uma verificação."""
    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "nome": nome,
        "tipo": tipo,
        "alvo": alvo,
        "status": status,
        "tempo_ms": tempo_ms,
        "detalhe": detalhe,
    }


def verificar_ping(nome, endereco, timeout):
    """Verifica um host via ping (ICMP).

    Se o ping não for viável neste ambiente (sem permissão para ICMP ou sem
    o utilitário `ping`), faz o fallback para uma tentativa de conexão TCP
    nas portas 443/80, que é o comportamento esperado em redes restritas.
    """
    # Parâmetros do ping conforme o sistema operacional
    if platform.system().lower().startswith("win"):
        comando = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), endereco]
    else:
        comando = ["ping", "-c", "1", "-W", str(max(1, int(timeout))), endereco]

    try:
        inicio = time.perf_counter()
        # errors="replace": no Windows em português, a saída do ping vem em
        # outra codificação (acentos como "média"); sem isso, a leitura
        # quebra com UnicodeDecodeError e o stdout volta None.
        proc = subprocess.run(
            comando, capture_output=True, text=True, errors="replace",
            timeout=timeout + 2,
        )
        decorrido_ms = round((time.perf_counter() - inicio) * 1000, 1)

        if proc.returncode == 0:
            # Tenta extrair o tempo real do ping da saída
            # (ex.: "time=12.3 ms" em inglês, "tempo=12ms" no Windows PT-BR)
            match = re.search(r"(?:time|tempo)[=<]([\d.,]+)\s*ms", proc.stdout or "")
            if match:
                decorrido_ms = float(match.group(1).replace(",", "."))
            return _resultado(nome, "ping", endereco, "UP", decorrido_ms, "Resposta ICMP recebida")
    except FileNotFoundError:
        # Utilitário ping não existe neste ambiente -> cai para o fallback TCP
        pass
    except subprocess.TimeoutExpired:
        return _resultado(nome, "ping", endereco, "DOWN", "", "Ping sem resposta (timeout)")

    # Fallback: tenta abrir uma conexão TCP (443 e depois 80)
    for porta in (443, 80):
        resultado_tcp = verificar_tcp(nome, endereco, porta, timeout)
        if resultado_tcp["status"] == "UP":
            resultado_tcp["tipo"] = "ping"
            resultado_tcp["alvo"] = endereco
            resultado_tcp["detalhe"] = f"Sem resposta ICMP; host respondeu via TCP/{porta}"
            return resultado_tcp
    return _resultado(nome, "ping", endereco, "DOWN", "", "Sem resposta no ping nem via TCP (443/80)")


def verificar_tcp(nome, endereco, porta, timeout):
    """Verifica se uma porta TCP está aceitando conexões."""
    inicio = time.perf_counter()
    try:
        with socket.create_connection((endereco, porta), timeout=timeout):
            tempo_ms = round((time.perf_counter() - inicio) * 1000, 1)
            return _resultado(nome, "tcp", f"{endereco}:{porta}", "UP", tempo_ms, "Porta aberta")
    except OSError as erro:
        return _resultado(nome, "tcp", f"{endereco}:{porta}", "DOWN", "", f"Porta inacessível ({erro.__class__.__name__})")


def verificar_http(nome, url, timeout):
    """Verifica uma URL HTTP/HTTPS e registra o código de status."""
    inicio = time.perf_counter()
    requisicao = urllib.request.Request(url, headers={"User-Agent": "monitor-noc-python/1.0"})
    try:
        with urllib.request.urlopen(requisicao, timeout=timeout) as resposta:
            tempo_ms = round((time.perf_counter() - inicio) * 1000, 1)
            status = "UP" if resposta.status < 400 else "DOWN"
            return _resultado(nome, "http", url, status, tempo_ms, f"HTTP {resposta.status}")
    except urllib.error.HTTPError as erro:
        tempo_ms = round((time.perf_counter() - inicio) * 1000, 1)
        return _resultado(nome, "http", url, "DOWN", tempo_ms, f"HTTP {erro.code}")
    except (urllib.error.URLError, OSError) as erro:
        return _resultado(nome, "http", url, "DOWN", "", f"Erro de conexão ({erro})")


def verificar_alvo(alvo, timeout_padrao):
    """Despacha a verificação conforme o tipo do alvo."""
    nome = alvo.get("nome", alvo.get("endereco", "sem nome"))
    tipo = str(alvo.get("tipo", "ping")).lower()
    timeout = float(alvo.get("timeout_segundos", timeout_padrao))

    if tipo == "ping":
        return verificar_ping(nome, alvo["endereco"], timeout)
    if tipo == "tcp":
        return verificar_tcp(nome, alvo["endereco"], int(alvo["porta"]), timeout)
    if tipo == "http":
        return verificar_http(nome, alvo["url"], timeout)
    return _resultado(nome, tipo, str(alvo), "DOWN", "", f"Tipo de alvo desconhecido: {tipo}")


# ---------------------------------------------------------------------------
# Configuração, log e exibição
# ---------------------------------------------------------------------------


def carregar_config(caminho):
    """Carrega e valida o arquivo JSON de configuração."""
    if not os.path.exists(caminho):
        print(f"Erro: arquivo de configuração não encontrado: {caminho}", file=sys.stderr)
        print("Dica: copie o arquivo 'alvos.exemplo.json' para 'alvos.json' e ajuste os alvos.", file=sys.stderr)
        sys.exit(1)
    try:
        with open(caminho, encoding="utf-8") as arquivo:
            config = json.load(arquivo)
    except json.JSONDecodeError as erro:
        print(f"Erro: JSON inválido em {caminho}: {erro}", file=sys.stderr)
        sys.exit(1)
    if not config.get("alvos"):
        print(f"Erro: nenhum alvo definido em {caminho} (chave 'alvos' vazia ou ausente).", file=sys.stderr)
        sys.exit(1)
    return config


def registrar_csv(caminho_saida, resultados):
    """Acrescenta os resultados ao log CSV (cria o arquivo/cabeçalho se preciso)."""
    diretorio = os.path.dirname(caminho_saida)
    if diretorio:
        os.makedirs(diretorio, exist_ok=True)
    arquivo_existe = os.path.exists(caminho_saida)
    campos = ["timestamp", "nome", "tipo", "alvo", "status", "tempo_ms", "detalhe"]
    with open(caminho_saida, "a", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=campos)
        if not arquivo_existe:
            escritor.writeheader()
        escritor.writerows(resultados)


def exibir_resultados(resultados):
    """Mostra a tabela de resultados do ciclo e os alertas de queda."""
    print(f"\n{'ALVO':<28} {'TIPO':<6} {'STATUS':<7} {'TEMPO':>10}  DETALHE")
    print("-" * 95)
    for r in resultados:
        tempo = f"{r['tempo_ms']} ms" if r["tempo_ms"] != "" else "-"
        print(f"{r['nome']:<28} {r['tipo']:<6} {r['status']:<7} {tempo:>10}  {r['detalhe']}")

    total = len(resultados)
    no_ar = sum(1 for r in resultados if r["status"] == "UP")
    fora = [r for r in resultados if r["status"] != "UP"]

    print("-" * 95)
    print(f"Resumo: {no_ar}/{total} alvos UP | {len(fora)} DOWN")
    for r in fora:
        print(f"  ⚠ ALERTA: {r['nome']} ({r['alvo']}) está DOWN — {r['detalhe']}")
    return len(fora)


# ---------------------------------------------------------------------------
# Programa principal
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(description="Monitor NOC — monitoramento simples de hosts e serviços")
    parser.add_argument("--config", default="alvos.json", help="Arquivo JSON de alvos (padrão: alvos.json)")
    parser.add_argument("--saida", default=os.path.join("logs", "monitoramento.csv"), help="Arquivo CSV de log")
    parser.add_argument("--ciclos", type=int, default=1, help="Número de ciclos de verificação (padrão: 1)")
    parser.add_argument("--intervalo", type=int, default=30, help="Segundos entre ciclos (padrão: 30)")
    args = parser.parse_args()

    config = carregar_config(args.config)
    timeout_padrao = float(config.get("timeout_segundos", 3))

    print(f"Monitor NOC — {len(config['alvos'])} alvo(s), {args.ciclos} ciclo(s), log em {args.saida}")

    for ciclo in range(1, args.ciclos + 1):
        if args.ciclos > 1:
            print(f"\n=== Ciclo {ciclo}/{args.ciclos} — {datetime.now().strftime('%d/%m/%Y %H:%M:%S')} ===")
        resultados = [verificar_alvo(alvo, timeout_padrao) for alvo in config["alvos"]]
        exibir_resultados(resultados)
        registrar_csv(args.saida, resultados)
        if ciclo < args.ciclos:
            time.sleep(args.intervalo)

    print(f"\nResultados registrados em: {args.saida}")


if __name__ == "__main__":
    main()
